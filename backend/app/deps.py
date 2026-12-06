"""Request dependencies: who is calling, which restaurant they act for, and a DB session.

Services MUST scope every restaurant-data query with principal.restaurant_id: the database does not
filter rows for us (single superuser login, no row level security).
"""
from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID

import jwt
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import SessionLocal
from app.errors import AppError
from app.models import Group, Membership, Restaurant, Role, User
from app.security import decode_session_token

SUPER_ADMIN = "super_admin"


@dataclass
class Principal:
    user: User
    role: str  # a Role value or "super_admin"
    session: AsyncSession
    restaurant: Restaurant | None = None
    group: Group | None = None
    membership: Membership | None = None

    @property
    def restaurant_id(self) -> UUID | None:
        return self.restaurant.id if self.restaurant else None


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
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        raise _unauthenticated() from None

    if restaurant_id is None:
        async with SessionLocal() as session:
            user = await session.get(User, user_id)
            if not user or not user.is_super_admin or not user.active or user.token_version != token_version:
                raise _unauthenticated()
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
        yield Principal(
            user=user,
            role=membership.role.value,
            session=session,
            restaurant=restaurant,
            group=restaurant.group,
            membership=membership,
        )


def require_roles(*roles: str):
    allowed = {r.value if isinstance(r, Role) else r for r in roles}

    async def checker(principal: Principal = Depends(get_principal)) -> Principal:
        if principal.role not in allowed:
            raise AppError(403, "FORBIDDEN", "You do not have permission for this action")
        return principal

    return checker


STAFF_ADMINS = (Role.owner, Role.manager)
