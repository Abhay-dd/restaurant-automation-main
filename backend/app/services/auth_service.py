from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import SUPER_ADMIN, Principal
from app.errors import AppError
from app.models import Membership, Restaurant, User
from app.schemas.auth import LoginIn
from app.security import DUMMY_PASSWORD_HASH, create_session_token, hash_password, verify_password
from app.services.chain_service import MASTER_USERNAME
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


async def _stamp_login(db: AsyncSession, user: User) -> None:
    user.last_login_at = datetime.now(UTC)
    await db.commit()


async def _first_membership(db: AsyncSession, user: User, slug: str | None) -> Membership | None:
    """The user's active membership at `slug`, else at their first open outlet (then any)."""
    stmt = (select(Membership).join(Restaurant, Restaurant.id == Membership.restaurant_id)
            .where(Membership.user_id == user.id, Membership.active.is_(True)))
    if slug:
        stmt = stmt.where(Restaurant.slug == slug.lower())
    return await db.scalar(stmt.order_by(Restaurant.active.desc(), Membership.created_at).limit(1))


async def login(platform: AsyncSession, data: LoginIn) -> tuple[dict, str]:
    """The restaurant is not known until the user is found, so lookups here span restaurants.

    Every failure returns the same 401 and costs one bcrypt check, so responses do not reveal
    which accounts, restaurants or states exist.
    """
    identifier = data.identifier.strip()
    user: User | None = None
    membership: Membership | None = None
    restaurant: Restaurant | None = None

    if "@" in identifier or not data.restaurant_slug:
        # an email, or a chain's master ID (`<chain>_master`, no restaurant code needed)
        key = func.lower(User.email) if "@" in identifier else User.login_id
        user = await platform.scalar(select(User).where(key == identifier.lower()))
        if user and not user.is_super_admin:
            membership = await _first_membership(platform, user, data.restaurant_slug)
    elif data.restaurant_slug:
        restaurant = await platform.scalar(select(Restaurant).where(Restaurant.slug == data.restaurant_slug.lower()))
        if not restaurant and identifier.lower() in (MASTER_USERNAME, data.restaurant_slug.lower()):
            # the master ID typed into the restaurant-code box, with `owner` (or the ID again) as the username
            user = await platform.scalar(select(User).where(User.login_id == data.restaurant_slug.lower()))
            membership = await _first_membership(platform, user, None) if user else None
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
            if not membership:  # a master ID typed together with a restaurant code
                user = await platform.scalar(select(User).where(User.login_id == identifier.lower()))
                membership = await _first_membership(platform, user, data.restaurant_slug) if user else None
                restaurant = None

    if membership and restaurant is None:
        restaurant = await platform.get(Restaurant, membership.restaurant_id)

    password_ok = verify_password(data.password, user.password_hash if user else DUMMY_PASSWORD_HASH)
    if not user or not password_ok or not user.active:
        raise _invalid()

    if user.is_super_admin:
        await _stamp_login(platform, user)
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

    await _stamp_login(platform, user)
    token = create_session_token(user.id, restaurant.id, user.token_version)
    return session_payload(user, membership.role.value, restaurant, membership), token


def _switchable(principal: Principal):
    """Active memberships of the caller at active outlets of the SAME chain or venue: never another entity."""
    return (select(Restaurant, Membership)
            .join(Membership, Membership.restaurant_id == Restaurant.id)
            .where(Membership.user_id == principal.user.id, Membership.active.is_(True),
                   Restaurant.group_id == principal.restaurant.group_id, Restaurant.active.is_(True))
            .order_by(Restaurant.name))


async def outlets(principal: Principal) -> list[dict]:
    if principal.restaurant is None:  # the super admin works at platform level
        return []
    rows = (await principal.session.execute(_switchable(principal))).all()
    return [{"id": r.id, "name": r.name, "slug": r.slug, "role": m.role.value,
             "current": r.id == principal.restaurant_id} for r, m in rows]


async def switch_outlet(principal: Principal, restaurant_id: UUID) -> tuple[dict, str]:
    """Move this session to another outlet of the same chain without signing in again (the master owner works
    across every outlet). The new outlet's own membership decides the role there."""
    if principal.restaurant is None:
        raise AppError(404, "OUTLET_NOT_AVAILABLE", "You have no access to that outlet")
    row = (await principal.session.execute(
        _switchable(principal).where(Restaurant.id == restaurant_id))).first()
    if not row:
        raise AppError(404, "OUTLET_NOT_AVAILABLE", "You have no access to that outlet")
    restaurant, membership = row
    user = principal.user
    token = create_session_token(user.id, restaurant.id, user.token_version, principal.login_at)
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


async def update_profile(principal: Principal, name: str | None, phone: str | None, phone_set: bool) -> None:
    """Own name and phone. Phone is a login identifier, so it must stay unique inside the restaurant."""
    from app.services.common import clean_phone
    from app.services.staff_service import _assert_phone_free

    user = await principal.session.merge(principal.user)
    if name:
        user.name = name
    if phone_set:
        cleaned = clean_phone(phone)
        if principal.restaurant_id:
            await _assert_phone_free(principal, cleaned, exclude_user=user.id)
        user.phone = cleaned
    await principal.session.commit()
