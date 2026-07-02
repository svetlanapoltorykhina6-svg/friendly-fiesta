from __future__ import annotations

from collections.abc import AsyncIterator
import logging
from urllib.parse import parse_qsl

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from bot_helper.bot.dispatcher import is_allowed_user
from bot_helper.core.config import Settings
from bot_helper.db.models import User, UserRole
from bot_helper.db.repositories import UserRepository
from bot_helper.db.session import async_session_factory
from bot_helper.miniapp.auth import MiniAppAuthError, verify_init_data

logger = logging.getLogger(__name__)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with async_session_factory() as session:
        yield session


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


async def get_current_user(
    request: Request,
    session: AsyncSession = Depends(get_session),
    x_telegram_init_data: str | None = Header(default=None),
) -> User:
    settings = get_settings(request)
    try:
        telegram_user = verify_init_data(x_telegram_init_data or "", settings)
    except MiniAppAuthError as exc:
        fields = sorted(
            key
            for key, _value in parse_qsl(
                x_telegram_init_data or "",
                keep_blank_values=True,
            )
        )
        logger.warning(
            "miniapp auth header rejected",
            extra={
                "event": "miniapp_auth_header_rejected",
                "component": "miniapp",
                "reason": str(exc),
                "init_data_length": len(x_telegram_init_data or ""),
                "init_data_fields": fields,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Telegram initData is invalid",
        ) from exc

    if not is_allowed_user(settings, telegram_user.telegram_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not allowed",
        )

    repository = UserRepository(session)
    user = await repository.get_by_telegram_id(telegram_user.telegram_id)
    role = (
        UserRole.ADMIN
        if telegram_user.telegram_id in settings.admin_telegram_ids
        else UserRole.CLIENT
    )
    if user is None:
        user = await repository.add(
            User(
                telegram_id=telegram_user.telegram_id,
                telegram_username=telegram_user.username,
                telegram_first_name=telegram_user.first_name,
                telegram_last_name=telegram_user.last_name,
                display_first_name=telegram_user.first_name,
                display_last_name=telegram_user.last_name,
                role=role,
                is_allowed=True,
            )
        )
    else:
        user.telegram_username = telegram_user.username
        user.telegram_first_name = telegram_user.first_name
        user.telegram_last_name = telegram_user.last_name
        user.role = role
        user.is_allowed = True
        await session.flush()

    await session.commit()
    return user
