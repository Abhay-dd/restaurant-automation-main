"""Request dependencies: who is calling, which restaurant they act for, and a DB session.

Services MUST scope every restaurant-data query with principal.restaurant_id: the database does not
filter rows for us (single superuser login, no row level security).
"""
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from uuid import UUID

import jwt
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import SessionLocal
from app.errors import AppError
from app.models import Group, Membership, Restaurant, Role, User
from app.security import decode_session_token, renewal_due
from app.utils.time import now_utc

SUPER_ADMIN = "super_admin"


@dataclass
class Principal:
    user: User
    role: str  # a Role value or "super_admin"
    session: AsyncSession
    restaurant: Restaurant | None = None
    group: Group | None = None
    membership: Membership | None = None
    login_at: int | None = None  # when this session's user signed in (an outlet switch keeps it)
    # Plain copy taken at login time: stays valid even if the session expires the ORM objects.
    restaurant_id: UUID | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        self.restaurant_id = self.restaurant.id if self.restaurant else None


def _unauthenticated() -> AppError:
    return AppError(401, "UNAUTHENTICATED", "Please log in again")


def _suspended() -> AppError:
    return AppError(403, "RESTAURANT_SUSPENDED", "This restaurant's access is suspended")


async def get_principal(request: Request) -> AsyncIterator[Principal]:
    token = request.cookies.get(settings.COOKIE_NAME)
    if not token:
        raise _unauthenticated()
    try:
        claims = decode_session_token(token)
        user_id = UUID(claims["sub"])
        restaurant_id = UUID(claims["rid"]) if claims.get("rid") else None
        token_version = int(claims.get("tv", -1))
        login_at = int(claims.get("lt", claims.get("iat", 0)))
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        raise _unauthenticated() from None

    if login_at and now_utc().timestamp() - login_at > settings.SESSION_MAX_DAYS * 86400:
        raise _unauthenticated()  # absolute cap, even for a cookie that keeps being renewed
    renew = (user_id, restaurant_id, token_version, login_at) if renewal_due(claims) else None

    if restaurant_id is None:
        async with SessionLocal() as session:
            user = await session.get(User, user_id)
            if not user or not user.is_super_admin or not user.active or user.token_version != token_version:
                raise _unauthenticated()
            request.state.renew_session = renew  # only set once the session is fully checked
            yield Principal(user=user, role=SUPER_ADMIN, session=session)
        return

    async with SessionLocal() as session:
        membership = await session.scalar(
            select(Membership).where(Membership.user_id == user_id, Membership.restaurant_id == restaurant_id)
        )
        restaurant = await session.get(Restaurant, restaurant_id)
        if not membership or not restaurant:
            raise _unauthenticated()
        user = membership.user
        if not user.active or user.token_version != token_version or not membership.active:
            raise _unauthenticated()
        if not restaurant.active or not restaurant.group.active:
            raise _suspended()
        # End the read transaction so services start their own.
        await session.commit()
        request.state.renew_session = renew  # the middleware re-issues the cookie (sliding session)
        yield Principal(
            user=user,
            role=membership.role.value,
            session=session,
            restaurant=restaurant,
            group=restaurant.group,
            membership=membership,
            login_at=login_at or None,
        )


def require_roles(*roles: str):
    allowed = {r.value if isinstance(r, Role) else r for r in roles}

    async def checker(principal: Principal = Depends(get_principal)) -> Principal:
        if principal.role not in allowed:
            raise AppError(403, "FORBIDDEN", "You do not have permission for this action")
        return principal

    return checker


STAFF_ADMINS = (Role.owner, Role.manager)
