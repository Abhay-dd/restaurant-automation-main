from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import SUPER_ADMIN, Principal
from app.errors import AppError
from app.models import Membership, Restaurant, User
from app.schemas.auth import LoginIn
from app.security import DUMMY_PASSWORD_HASH, create_session_token, hash_password, verify_password
from app.utils.phone import normalize_phone


def _invalid() -> AppError:
    return AppError(401, "INVALID_CREDENTIALS", "Incorrect login details")


def session_payload(
    user: User, role: str, restaurant: Restaurant | None, membership: Membership | None = None
) -> dict:
    return {
        "user": user,
        "role": role,
        "restaurant": restaurant,
        "group": restaurant.group if restaurant else None,
        "on_duty": membership.on_duty if membership else None,
    }


async def login(platform: AsyncSession, data: LoginIn) -> tuple[dict, str]:
    """The restaurant is not known until the user is found, so lookups here span restaurants.

    Every failure returns the same 401 and costs one bcrypt check, so responses do not reveal
    which accounts, restaurants or states exist.
    """
    identifier = data.identifier.strip()
    user: User | None = None
    membership: Membership | None = None
    restaurant: Restaurant | None = None

    if "@" in identifier:
        user = await platform.scalar(select(User).where(func.lower(User.email) == identifier.lower()))
        if user and not user.is_super_admin:
            stmt = select(Membership).where(Membership.user_id == user.id, Membership.active.is_(True))
            if data.restaurant_slug:
                stmt = stmt.join(Restaurant, Restaurant.id == Membership.restaurant_id).where(
                    Restaurant.slug == data.restaurant_slug.lower()
                )
            membership = await platform.scalar(stmt.order_by(Membership.created_at).limit(1))
    elif data.restaurant_slug:
        restaurant = await platform.scalar(select(Restaurant).where(Restaurant.slug == data.restaurant_slug.lower()))
        if restaurant:
            match = [Membership.username == identifier.lower()]
            phone = normalize_phone(identifier)
            if phone:
                match.append(User.phone == phone)
            membership = await platform.scalar(
                select(Membership)
                .join(User, User.id == Membership.user_id)
                .where(Membership.restaurant_id == restaurant.id, or_(*match))
                .limit(1)
            )
            user = membership.user if membership else None

    if membership and restaurant is None:
        restaurant = await platform.get(Restaurant, membership.restaurant_id)

    password_ok = verify_password(data.password, user.password_hash if user else DUMMY_PASSWORD_HASH)
    if not user or not password_ok or not user.active:
        raise _invalid()

    if user.is_super_admin:
        token = create_session_token(user.id, None, user.token_version)
        return session_payload(user, SUPER_ADMIN, None), token

    tenant_ok = (
        membership is not None
        and membership.active
        and restaurant is not None
        and restaurant.active
        and restaurant.group.active
    )
    if not tenant_ok:
        raise _invalid()

    token = create_session_token(user.id, restaurant.id, user.token_version)
    return session_payload(user, membership.role.value, restaurant, membership), token


async def change_password(principal: Principal, current: str, new: str) -> str:
    user = principal.user
    if not verify_password(current, user.password_hash):
        raise AppError(400, "WRONG_PASSWORD", "Current password is incorrect")
    session = principal.session
    user = await session.merge(user)
    user.password_hash = hash_password(new)
    user.token_version += 1  # every other session for this user is now invalid
    await session.commit()
    return create_session_token(user.id, principal.restaurant_id, user.token_version)
