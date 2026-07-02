from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import json
from typing import Any
from urllib.parse import parse_qsl

from bot_helper.core.config import Settings


class MiniAppAuthError(Exception):
    """Telegram WebApp initData cannot be trusted."""


@dataclass(frozen=True)
class TelegramWebAppUser:
    telegram_id: int
    username: str | None = None
    first_name: str | None = None
    last_name: str | None = None


def verify_init_data(
    init_data: str,
    settings: Settings,
    *,
    now: datetime | None = None,
    max_age: timedelta = timedelta(hours=24),
) -> TelegramWebAppUser:
    if not init_data:
        raise MiniAppAuthError("initData is empty")
    if not settings.telegram_bot_token:
        raise MiniAppAuthError("Telegram bot token is not configured")

    parsed = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = parsed.pop("hash", None)
    parsed.pop("signature", None)
    if not received_hash:
        raise MiniAppAuthError("initData hash is missing")

    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(parsed.items())
    )
    secret_key = hmac.new(
        b"WebAppData",
        settings.telegram_bot_token.encode(),
        hashlib.sha256,
    ).digest()
    calculated_hash = hmac.new(
        secret_key,
        data_check_string.encode(),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(calculated_hash, received_hash):
        raise MiniAppAuthError("initData hash is invalid")

    auth_date_raw = parsed.get("auth_date")
    if not auth_date_raw:
        raise MiniAppAuthError("auth_date is missing")
    try:
        auth_date = datetime.fromtimestamp(int(auth_date_raw), tz=UTC)
    except ValueError as exc:
        raise MiniAppAuthError("auth_date is invalid") from exc
    current_time = now or datetime.now(UTC)
    if current_time - auth_date > max_age:
        raise MiniAppAuthError("initData is expired")

    raw_user = parsed.get("user")
    if not raw_user:
        raise MiniAppAuthError("user is missing")
    try:
        user_payload: dict[str, Any] = json.loads(raw_user)
    except json.JSONDecodeError as exc:
        raise MiniAppAuthError("user payload is invalid") from exc

    try:
        telegram_id = int(user_payload["id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise MiniAppAuthError("user id is missing") from exc

    return TelegramWebAppUser(
        telegram_id=telegram_id,
        username=user_payload.get("username"),
        first_name=user_payload.get("first_name"),
        last_name=user_payload.get("last_name"),
    )
