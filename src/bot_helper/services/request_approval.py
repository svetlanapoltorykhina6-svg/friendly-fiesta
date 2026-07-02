from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from bot_helper.core.config import Settings
from bot_helper.db.models import MeetingRequest, MeetingRequestStatus
from bot_helper.db.repositories import MeetingRequestRepository
from bot_helper.services.google_calendar import (
    GoogleCalendarClient,
    GoogleCalendarEventCreate,
    GoogleCalendarEventResult,
)
from bot_helper.services.notifications import build_calendar_description


class MeetingRequestApprovalError(Exception):
    """Base error for DB-backed meeting request approval."""


class MeetingRequestNotFoundError(MeetingRequestApprovalError):
    """Meeting request does not exist."""


class MeetingRequestAlreadyProcessedError(MeetingRequestApprovalError):
    """Meeting request is not pending anymore."""


@dataclass(frozen=True)
class ApprovalResult:
    meeting_request: MeetingRequest
    calendar_result: GoogleCalendarEventResult


class MeetingRequestApprovalService:
    def __init__(
        self,
        settings: Settings,
        session: AsyncSession,
        google_calendar_client: GoogleCalendarClient,
    ) -> None:
        self.settings = settings
        self.repository = MeetingRequestRepository(session)
        self.google_calendar_client = google_calendar_client

    async def approve(self, request_id: UUID) -> ApprovalResult:
        meeting_request = await self._get_pending(request_id)
        calendar_result = await self.google_calendar_client.create_event(
            GoogleCalendarEventCreate(
                request_id=str(meeting_request.id),
                title=meeting_request.title,
                description=build_calendar_description(meeting_request),
                start_at=meeting_request.start_at,
                end_at=meeting_request.end_at,
                attendee_email=meeting_request.email,
                timezone=meeting_request.timezone,
                enable_google_meet=self.settings.enable_google_meet,
            )
        )
        meeting_request.status = MeetingRequestStatus.APPROVED
        meeting_request.approved_at = datetime.now(UTC)
        meeting_request.google_event_id = calendar_result.event_id
        meeting_request.google_event_link = calendar_result.html_link
        meeting_request.google_meet_link = calendar_result.meet_link
        return ApprovalResult(meeting_request, calendar_result)

    async def reject(self, request_id: UUID) -> MeetingRequest:
        meeting_request = await self._get_pending(request_id)
        meeting_request.status = MeetingRequestStatus.REJECTED
        meeting_request.rejected_at = datetime.now(UTC)
        return meeting_request

    async def _get_pending(self, request_id: UUID) -> MeetingRequest:
        meeting_request = await self.repository.get_by_id_with_user(request_id)
        if meeting_request is None:
            raise MeetingRequestNotFoundError("Meeting request not found")
        if meeting_request.status != MeetingRequestStatus.PENDING:
            raise MeetingRequestAlreadyProcessedError("Meeting request is not pending")
        return meeting_request

