from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
import logging
from pathlib import Path
from uuid import UUID
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from bot_helper.core.config import Settings
from bot_helper.db.models import MeetingRequest, MeetingRequestStatus, User
from bot_helper.db.repositories import MeetingRequestRepository, UserRepository
from bot_helper.miniapp.auth import MiniAppAuthError, verify_init_data
from bot_helper.miniapp.dependencies import (
    get_current_user,
    get_session,
    get_settings,
)
from bot_helper.miniapp.schemas import (
    AuthVerifyRequest,
    AuthVerifyResponse,
    ConfigResponse,
    CreateMeetingRequestRequest,
    MeetingRequestEnvelope,
    MeetingRequestResponse,
    MeetingRequestsResponse,
    MiniAppUserResponse,
    SlotResponse,
    SlotsResponse,
)
from bot_helper.services.availability import AvailabilityConfig, AvailabilityService
from bot_helper.services.calendar import FakeCalendarBusyProvider, TimeInterval
from bot_helper.services.exceptions import SlotUnavailableError, ValidationError
from bot_helper.services.meeting_requests import (
    MeetingRequestCreate,
    MeetingRequestService,
    RedisPendingHoldProvider,
    validate_duration,
)
from bot_helper.services.google_calendar import (
    GoogleCalendarClient,
    GoogleCalendarConfigurationError,
    GoogleCalendarError,
)
from bot_helper.services.notifications import (
    format_date_label,
    format_time_range,
    local_start_end,
    notify_admins_new_request,
    notify_admins_request_cancelled,
    notify_user_request_created,
    notify_user_request_approved,
    notify_user_request_rejected,
)
from bot_helper.services.request_approval import (
    MeetingRequestAlreadyProcessedError,
    MeetingRequestApprovalService,
    MeetingRequestNotFoundError,
)
from bot_helper.redis.client import redis_client

router = APIRouter()
logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parents[1] / "static" / "miniapp"


@router.get("/miniapp/", include_in_schema=False)
async def miniapp_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@router.post("/miniapp/api/auth/verify")
async def verify_auth(
    payload: AuthVerifyRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> AuthVerifyResponse:
    settings = get_settings(request)
    try:
        telegram_user = verify_init_data(payload.init_data, settings)
    except MiniAppAuthError as exc:
        fields = sorted(
            key
            for key, _value in parse_qsl(payload.init_data, keep_blank_values=True)
        )
        logger.warning(
            "miniapp auth rejected",
            extra={
                "event": "miniapp_auth_rejected",
                "component": "miniapp",
                "reason": str(exc),
                "init_data_length": len(payload.init_data),
                "init_data_fields": fields,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Telegram initData is invalid",
        ) from exc

    from bot_helper.bot.dispatcher import is_allowed_user

    if not is_allowed_user(settings, telegram_user.telegram_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not allowed",
        )

    repository = UserRepository(session)
    user = await repository.get_by_telegram_id(telegram_user.telegram_id)
    role = "admin" if telegram_user.telegram_id in settings.admin_telegram_ids else "client"
    if user is None:
        from bot_helper.db.models import UserRole

        user = await repository.add(
            User(
                telegram_id=telegram_user.telegram_id,
                telegram_username=telegram_user.username,
                telegram_first_name=telegram_user.first_name,
                telegram_last_name=telegram_user.last_name,
                display_first_name=telegram_user.first_name,
                display_last_name=telegram_user.last_name,
                role=UserRole.ADMIN if role == "admin" else UserRole.CLIENT,
                is_allowed=True,
            )
        )
    await session.commit()

    return AuthVerifyResponse(
        user=MiniAppUserResponse(
            telegram_id=user.telegram_id,
            first_name=user.telegram_first_name,
            username=user.telegram_username,
            role=role,
        ),
        is_allowed=True,
    )


@router.get("/miniapp/api/config")
async def config(
    settings: Settings = Depends(get_settings),
    _user: User = Depends(get_current_user),
) -> ConfigResponse:
    return ConfigResponse(
        timezone=settings.default_timezone,
        allowed_meeting_durations=settings.allowed_meeting_durations,
        booking_horizon_days=settings.booking_horizon_days,
        default_duration_minutes=settings.meeting_duration_minutes,
    )


@router.get("/miniapp/api/slots")
async def slots(
    target_date: date = Query(alias="date"),
    duration_minutes: int = Query(),
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_session),
    _user: User = Depends(get_current_user),
) -> SlotsResponse:
    try:
        validate_duration(duration_minutes, settings.allowed_meeting_durations)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Duration is not allowed",
        ) from exc

    availability_service = AvailabilityService(
        AvailabilityConfig.from_settings(settings, duration_minutes=duration_minutes),
        FakeCalendarBusyProvider(),
    )
    now = datetime.now(UTC)
    range_end = now + timedelta(days=settings.booking_horizon_days + 2)
    pending_intervals = await _get_pending_intervals(session, now, range_end)
    hold_provider = RedisPendingHoldProvider(redis_client)
    held_intervals = await hold_provider.get_held_intervals(now, range_end)
    available_slots = await availability_service.get_available_slots(
        now=now,
        pending_intervals=[*pending_intervals, *held_intervals],
    )
    filtered_slots = [
        slot for slot in available_slots if slot.local_date == target_date
    ]
    return SlotsResponse(
        date=target_date.isoformat(),
        duration_minutes=duration_minutes,
        slots=[
            SlotResponse(
                start_at=slot.start_at,
                end_at=slot.end_at,
                local_date=slot.local_date.isoformat(),
                local_start_time=slot.local_start_time.strftime("%H:%M"),
                local_end_time=slot.local_end_time.strftime("%H:%M"),
                label=slot.local_start_time.strftime("%H:%M"),
            )
            for slot in filtered_slots
        ],
    )


@router.post("/miniapp/api/requests", status_code=status.HTTP_201_CREATED)
async def create_request(
    payload: CreateMeetingRequestRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
) -> MeetingRequestEnvelope:
    try:
        validate_duration(payload.duration_minutes, settings.allowed_meeting_durations)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Duration is not allowed",
        ) from exc

    availability_service = AvailabilityService(
        AvailabilityConfig.from_settings(
            settings,
            duration_minutes=payload.duration_minutes,
        ),
        FakeCalendarBusyProvider(),
    )
    hold_provider = RedisPendingHoldProvider(redis_client)
    service = MeetingRequestService(settings, availability_service, hold_provider)
    now = datetime.now(UTC)
    range_end = now + timedelta(days=settings.booking_horizon_days + 2)
    pending_intervals = await _get_pending_intervals(session, now, range_end)
    pending_intervals.extend(await hold_provider.get_held_intervals(now, range_end))

    try:
        meeting_request = await service.build_pending_request(
            MeetingRequestCreate(
                user_id=user.id,
                title=payload.title,
                email=payload.email,
                start_at=payload.start_at,
                duration_minutes=payload.duration_minutes,
                description=payload.description,
                timezone=settings.default_timezone,
            ),
            now=now,
            pending_intervals=pending_intervals,
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except SlotUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Selected slot is not available",
        ) from exc

    repository = MeetingRequestRepository(session)
    existing = await repository.get_by_idempotency_key(meeting_request.idempotency_key)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Meeting request already exists",
        )
    meeting_request = await repository.add(meeting_request)
    await session.commit()

    bot = getattr(request.app.state, "telegram_bot", None)
    await notify_user_request_created(bot, user.telegram_id, meeting_request, settings)
    await notify_admins_new_request(bot, settings, meeting_request)

    return MeetingRequestEnvelope(
        request=serialize_meeting_request(meeting_request, settings)
    )


@router.get("/miniapp/api/requests")
async def list_requests(
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
) -> MeetingRequestsResponse:
    repository = MeetingRequestRepository(session)
    meeting_requests = await repository.list_by_user(user.id)
    return MeetingRequestsResponse(
        requests=[
            serialize_meeting_request(meeting_request, settings)
            for meeting_request in meeting_requests
        ]
    )


@router.post("/miniapp/api/requests/{request_id}/cancel")
async def cancel_request(
    request_id: UUID,
    request: Request,
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
) -> MeetingRequestEnvelope:
    repository = MeetingRequestRepository(session)
    meeting_request = await repository.get_by_id(request_id)
    if meeting_request is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meeting request not found",
        )
    if meeting_request.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Meeting request belongs to another user",
        )
    if meeting_request.status != MeetingRequestStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Meeting request cannot be cancelled",
        )

    meeting_request.status = MeetingRequestStatus.CANCELLED_BY_USER
    meeting_request.cancelled_at = datetime.now(UTC)
    await session.commit()

    bot = getattr(request.app.state, "telegram_bot", None)
    await notify_admins_request_cancelled(bot, settings, meeting_request)

    return MeetingRequestEnvelope(
        request=serialize_meeting_request(meeting_request, settings)
    )


@router.get("/miniapp/api/admin/requests")
async def list_admin_requests(
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
) -> MeetingRequestsResponse:
    ensure_admin(user, settings)
    repository = MeetingRequestRepository(session)
    meeting_requests = await repository.list_by_status(MeetingRequestStatus.PENDING)
    return MeetingRequestsResponse(
        requests=[
            serialize_meeting_request(meeting_request, settings)
            for meeting_request in meeting_requests
        ]
    )


@router.post("/miniapp/api/admin/requests/{request_id}/approve")
async def approve_admin_request(
    request_id: UUID,
    request: Request,
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
) -> MeetingRequestEnvelope:
    ensure_admin(user, settings)
    service = MeetingRequestApprovalService(
        settings,
        session,
        GoogleCalendarClient(settings),
    )
    try:
        approval = await service.approve(request_id)
        await session.commit()
    except MeetingRequestNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meeting request not found",
        ) from exc
    except MeetingRequestAlreadyProcessedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Meeting request is already processed",
        ) from exc
    except GoogleCalendarConfigurationError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except GoogleCalendarError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    meeting_request = approval.meeting_request
    bot = getattr(request.app.state, "telegram_bot", None)
    await notify_user_request_approved(
        bot,
        meeting_request.user.telegram_id,
        meeting_request,
        settings,
    )
    return MeetingRequestEnvelope(
        request=serialize_meeting_request(meeting_request, settings)
    )


@router.post("/miniapp/api/admin/requests/{request_id}/reject")
async def reject_admin_request(
    request_id: UUID,
    request: Request,
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
) -> MeetingRequestEnvelope:
    ensure_admin(user, settings)
    service = MeetingRequestApprovalService(
        settings,
        session,
        GoogleCalendarClient(settings),
    )
    try:
        meeting_request = await service.reject(request_id)
        await session.commit()
    except MeetingRequestNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meeting request not found",
        ) from exc
    except MeetingRequestAlreadyProcessedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Meeting request is already processed",
        ) from exc

    bot = getattr(request.app.state, "telegram_bot", None)
    await notify_user_request_rejected(
        bot,
        meeting_request.user.telegram_id,
        meeting_request,
        settings,
    )
    return MeetingRequestEnvelope(
        request=serialize_meeting_request(meeting_request, settings)
    )


async def _get_pending_intervals(
    session: AsyncSession,
    range_start: datetime,
    range_end: datetime,
) -> list[TimeInterval]:
    repository = MeetingRequestRepository(session)
    pending_requests = await repository.list_pending_between(range_start, range_end)
    return [
        TimeInterval(request.start_at, request.end_at)
        for request in pending_requests
    ]


def serialize_meeting_request(
    meeting_request: MeetingRequest,
    settings: Settings,
) -> MeetingRequestResponse:
    start_local, end_local = local_start_end(
        meeting_request,
        settings.default_timezone,
    )
    return MeetingRequestResponse(
        id=meeting_request.id,
        status=meeting_request.status.value,
        title=meeting_request.title,
        email=meeting_request.email,
        description=meeting_request.description,
        start_at=meeting_request.start_at,
        end_at=meeting_request.end_at,
        local_date_label=format_date_label(start_local),
        local_time_label=format_time_range(start_local, end_local),
        duration_minutes=meeting_request.duration_minutes,
        google_event_link=meeting_request.google_event_link,
        google_meet_link=meeting_request.google_meet_link,
        created_at=meeting_request.created_at,
    )


def ensure_admin(user: User, settings: Settings) -> None:
    if user.telegram_id not in settings.admin_telegram_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access is required",
        )
