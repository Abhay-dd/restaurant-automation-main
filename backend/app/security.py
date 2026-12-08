from datetime import UTC, datetime, timedelta
from uuid import UUID

import bcrypt
import jwt
from fastapi import Response

from app.config import settings

# Used when no user matches, so failed logins take the same time either way.
DUMMY_PASSWORD_HASH = bcrypt.hashpw(b"dummy-password-for-timing", bcrypt.gensalt(settings.BCRYPT_ROUNDS)).decode()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(settings.BCRYPT_ROUNDS)).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def create_session_token(
    user_id: UUID, restaurant_id: UUID | None, token_version: int, login_at: int | None = None
) -> str:
    """`lt` = when the user logged in (epoch seconds); renewals keep it, so SESSION_MAX_DAYS is a hard cap."""
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "rid": str(restaurant_id) if restaurant_id else None,
        "tv": token_version,
        "lt": login_at or int(now.timestamp()),
        "iat": now,
        "exp": now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def renewal_due(claims: dict) -> bool:
    """True when an accepted session should get a fresh cookie (sliding expiry, within the absolute cap)."""
    now = datetime.now(UTC).timestamp()
    issued = claims.get("iat", 0)
    login_at = claims.get("lt", issued)
    return (now - issued > settings.SESSION_RENEW_AFTER_MINUTES * 60
            and now - login_at < settings.SESSION_MAX_DAYS * 86400)


def decode_session_token(token: str) -> dict:
    return jwt.decode(
        token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM], options={"require": ["sub", "exp"]}
    )


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        settings.COOKIE_NAME,
        token,
        max_age=settings.JWT_EXPIRE_MINUTES * 60,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        domain=settings.COOKIE_DOMAIN or None,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        settings.COOKIE_NAME,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        domain=settings.COOKIE_DOMAIN or None,
        path="/",
    )
