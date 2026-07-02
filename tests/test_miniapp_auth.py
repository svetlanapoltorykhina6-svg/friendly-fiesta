from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import json
from urllib.parse import quote, urlencode

import pytest

from bot_helper.core.config import Settings
from bot_helper.miniapp.auth import MiniAppAuthError, verify_init_data


def signed_init_data(
    *,
    token: str,
    user: dict,
    auth_date: int,
    signature: str | None = None,
) -> str:
    payload = {
        "auth_date": str(auth_date),
        "query_id": "test-query",
        "user": json.dumps(user, separators=(",", ":")),
    }
    if signature is not None:
        payload["signature"] = signature
    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(payload.items())
    )
    secret_key = hmac.new(
        b"WebAppData",
        token.encode(),
        hashlib.sha256,
    ).digest()
    payload["hash"] = hmac.new(
        secret_key,
        data_check_string.encode(),
        hashlib.sha256,
    ).hexdigest()
    return urlencode(payload)


def test_verifies_valid_init_data() -> None:
    token = "123456:test-token"
    now = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    init_data = signed_init_data(
        token=token,
        user={"id": 42, "first_name": "Test", "username": "tester"},
        auth_date=int(now.timestamp()),
    )

    user = verify_init_data(
        init_data,
        Settings(telegram_bot_token=token),
        now=now,
    )

    assert user.telegram_id == 42
    assert user.first_name == "Test"
    assert user.username == "tester"


def test_rejects_invalid_hash() -> None:
    token = "123456:test-token"
    now = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    init_data = signed_init_data(
        token=token,
        user={"id": 42},
        auth_date=int(now.timestamp()),
    ).replace("hash=", "hash=broken")

    with pytest.raises(MiniAppAuthError):
        verify_init_data(
            init_data,
            Settings(telegram_bot_token=token),
            now=now,
        )


def test_includes_telegram_signature_for_hash_validation() -> None:
    token = "123456:test-token"
    now = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    init_data = signed_init_data(
        token=token,
        user={"id": 42, "first_name": "Test"},
        auth_date=int(now.timestamp()),
        signature="telegram-ed25519-signature",
    )

    user = verify_init_data(
        init_data,
        Settings(telegram_bot_token=token),
        now=now,
    )

    assert user.telegram_id == 42


def test_verifies_raw_encoded_data_check_string() -> None:
    token = "123456:test-token"
    now = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    raw_user = quote(
        json.dumps({"id": 42, "first_name": "Test User"}, separators=(",", ":")),
        safe="",
    )
    payload = {
        "auth_date": str(int(now.timestamp())),
        "query_id": "test-query",
        "user": raw_user,
    }
    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(payload.items())
    )
    secret_key = hmac.new(
        b"WebAppData",
        token.encode(),
        hashlib.sha256,
    ).digest()
    raw_init_data = urlencode(
        {
            "auth_date": payload["auth_date"],
            "query_id": payload["query_id"],
            "user": raw_user,
            "hash": hmac.new(
                secret_key,
                data_check_string.encode(),
                hashlib.sha256,
            ).hexdigest(),
        }
    ).replace("%25", "%")

    user = verify_init_data(
        raw_init_data,
        Settings(telegram_bot_token=token),
        now=now,
    )

    assert user.telegram_id == 42
    assert user.first_name == "Test User"


def test_rejects_expired_init_data() -> None:
    token = "123456:test-token"
    now = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    init_data = signed_init_data(
        token=token,
        user={"id": 42},
        auth_date=int((now - timedelta(days=2)).timestamp()),
    )

    with pytest.raises(MiniAppAuthError):
        verify_init_data(
            init_data,
            Settings(telegram_bot_token=token),
            now=now,
        )
