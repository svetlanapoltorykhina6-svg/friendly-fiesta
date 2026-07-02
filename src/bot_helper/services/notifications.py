from __future__ import annotations

from datetime import datetime
import logging
from zoneinfo import ZoneInfo

from aiogram import Bot

from bot_helper.bot.keyboards import admin_request_keyboard, main_menu_keyboard
from bot_helper.core.config import Settings
from bot_helper.db.models import MeetingRequest

logger = logging.getLogger("bot_helper.notifications")


WEEKDAY_LABELS = {
    1: "Пн",
    2: "Вт",
    3: "Ср",
    4: "Чт",
    5: "Пт",
    6: "Сб",
    7: "Вс",
}

MONTH_LABELS = {
    1: "января",
    2: "февраля",
    3: "марта",
    4: "апреля",
    5: "мая",
    6: "июня",
    7: "июля",
    8: "августа",
    9: "сентября",
    10: "октября",
    11: "ноября",
    12: "декабря",
}


def local_start_end(
    meeting_request: MeetingRequest,
    timezone: str,
) -> tuple[datetime, datetime]:
    tz = ZoneInfo(timezone)
    return (
        meeting_request.start_at.astimezone(tz),
        meeting_request.end_at.astimezone(tz),
    )


def format_date_label(value: datetime) -> str:
    return (
        f"{WEEKDAY_LABELS[value.isoweekday()]}, "
        f"{value.day} {MONTH_LABELS[value.month]}"
    )


def format_time_range(start_at: datetime, end_at: datetime) -> str:
    return f"{start_at.strftime('%H:%M')}-{end_at.strftime('%H:%M')}"


def format_meeting_request_for_user(
    meeting_request: MeetingRequest,
    timezone: str,
) -> str:
    start_local, end_local = local_start_end(meeting_request, timezone)
    return (
        f"Дата: {format_date_label(start_local)}\n"
        f"Время: {format_time_range(start_local, end_local)}\n"
        f"Длительность: {meeting_request.duration_minutes} минут\n"
        f"Тема: {meeting_request.title}"
    )


def build_calendar_description(meeting_request: MeetingRequest) -> str:
    telegram_id = (
        meeting_request.user.telegram_id
        if meeting_request.user is not None
        else "неизвестен"
    )
    parts = [
        meeting_request.description or "Описание не указано.",
        "",
        "Создано через Telegram Mini App.",
        f"Email клиента: {meeting_request.email}",
        f"Telegram user ID: {telegram_id}",
        f"Request ID: {meeting_request.id}",
    ]
    return "\n".join(parts)


async def notify_user_request_created(
    bot: Bot | None,
    telegram_id: int,
    meeting_request: MeetingRequest,
    settings: Settings,
) -> None:
    if bot is None:
        return
    await bot.send_message(
        telegram_id,
        "Заявка отправлена на согласование.\n\n"
        f"{format_meeting_request_for_user(meeting_request, settings.default_timezone)}",
        reply_markup=main_menu_keyboard(),
    )


async def notify_admins_new_request(
    bot: Bot | None,
    settings: Settings,
    meeting_request: MeetingRequest,
) -> None:
    if bot is None:
        return
    start_local, end_local = local_start_end(
        meeting_request,
        settings.default_timezone,
    )
    text = (
        "Новая заявка на встречу:\n\n"
        "Источник: Mini App\n"
        f"ID: {meeting_request.id}\n"
        f"Дата: {format_date_label(start_local)}\n"
        f"Время: {format_time_range(start_local, end_local)}\n"
        f"Длительность: {meeting_request.duration_minutes} минут\n"
        f"Тема: {meeting_request.title}\n"
        f"Email: {meeting_request.email}\n"
        "Выберите действие:"
    )
    for admin_id in settings.admin_telegram_ids:
        try:
            await bot.send_message(
                admin_id,
                text,
                reply_markup=admin_request_keyboard(str(meeting_request.id)),
            )
        except Exception as exc:  # pragma: no cover
            logger.error(
                "admin notification failed",
                extra={
                    "event": "admin_notification_failed",
                    "component": "notifications",
                    "telegram_id": admin_id,
                    "error_code": exc.__class__.__name__,
                },
            )


async def notify_admins_request_cancelled(
    bot: Bot | None,
    settings: Settings,
    meeting_request: MeetingRequest,
) -> None:
    if bot is None:
        return
    start_local, end_local = local_start_end(
        meeting_request,
        settings.default_timezone,
    )
    text = (
        "Пользователь отменил заявку.\n\n"
        f"Дата: {format_date_label(start_local)}\n"
        f"Время: {format_time_range(start_local, end_local)}\n"
        f"Длительность: {meeting_request.duration_minutes} минут\n"
        f"Тема: {meeting_request.title}\n"
        f"Email: {meeting_request.email}"
    )
    for admin_id in settings.admin_telegram_ids:
        try:
            await bot.send_message(admin_id, text)
        except Exception as exc:  # pragma: no cover
            logger.error(
                "admin cancellation notification failed",
                extra={
                    "event": "admin_cancellation_notification_failed",
                    "component": "notifications",
                    "telegram_id": admin_id,
                    "error_code": exc.__class__.__name__,
                },
            )


async def notify_user_request_approved(
    bot: Bot | None,
    telegram_id: int,
    meeting_request: MeetingRequest,
    settings: Settings,
) -> None:
    if bot is None:
        return
    calendar_status = (
        f"Google Meet: {meeting_request.google_meet_link}"
        if meeting_request.google_meet_link
        else "Google Meet: ссылка не получена от Google Calendar"
    )
    await bot.send_message(
        telegram_id,
        "Встреча подтверждена.\n\n"
        f"{format_meeting_request_for_user(meeting_request, settings.default_timezone)}\n"
        f"{calendar_status}",
        reply_markup=main_menu_keyboard(),
    )


async def notify_user_request_rejected(
    bot: Bot | None,
    telegram_id: int,
    meeting_request: MeetingRequest,
    settings: Settings,
) -> None:
    if bot is None:
        return
    await bot.send_message(
        telegram_id,
        "Заявка на встречу отклонена.\n\n"
        f"{format_meeting_request_for_user(meeting_request, settings.default_timezone)}",
        reply_markup=main_menu_keyboard(),
    )
