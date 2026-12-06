"""Super admin operations: deliberately cross-restaurant. Every query names the restaurant or group
it touches explicitly."""
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import AppError, not_found
from app.models import Group, Membership, Restaurant, Role, User
from app.schemas.admin import GroupCreate, RestaurantCreate, RestaurantUpdate, StatusChange
from app.security import hash_password
from app.services.common import clean_phone, conflict_from

RESERVED_SLUGS = {"admin", "api", "r", "t", "b", "login", "logout", "app", "static", "assets", "health", "socket-io"}


def _apply_status(obj: Group | Restaurant, data: StatusChange) -> None:
    changes = data.model_dump(exclude_unset=True)
    if changes.get("name"):
        obj.name = changes["name"]
    if "active" in changes and changes["active"] is not None and changes["active"] != obj.active:
        obj.active = changes["active"]
        obj.status_changed_at = datetime.now(UTC)
        obj.status_reason = changes.get("reason")
    elif "reason" in changes:
        obj.status_reason = changes["reason"]


# ---------- groups ----------

async def create_group(db: AsyncSession, data: GroupCreate) -> Group:
    group = Group(name=data.name)
    db.add(group)
    await db.commit()
    return group


async def list_groups(db: AsyncSession) -> list[Group]:
    return list((await db.scalars(select(Group).order_by(Group.name))).all())


async def update_group(db: AsyncSession, group_id: UUID, data: StatusChange) -> Group:
    """Deactivating a group force-stops every restaurant in the chain on their next request."""
    group = await db.get(Group, group_id)
    if not group:
        raise not_found("Group")
    _apply_status(group, data)
    await db.commit()
    return group


# ---------- restaurants ----------

def restaurant_out(r: Restaurant) -> dict:
    return {
        "id": r.id,
        "group_id": r.group_id,
        "group_name": r.group.name,
        "group_active": r.group.active,
        "name": r.name,
        "slug": r.slug,
        "phone": r.phone,
        "address": r.address,
        "active": r.active,
        "status_reason": r.status_reason,
        "status_changed_at": r.status_changed_at,
        "created_at": r.created_at,
    }


async def _owners(db: AsyncSession, restaurant_id: UUID) -> list[Membership]:
    stmt = select(Membership).where(Membership.restaurant_id == restaurant_id, Membership.role == Role.owner)
    return list((await db.scalars(stmt)).all())


async def _get_restaurant(db: AsyncSession, restaurant_id: UUID) -> Restaurant:
    restaurant = await db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise not_found("Restaurant")
    return restaurant


async def restaurant_detail(db: AsyncSession, restaurant_id: UUID) -> dict:
    restaurant = await _get_restaurant(db, restaurant_id)
    owners = [
        {
            "user_id": m.user.id,
            "name": m.user.name,
            "username": m.username,
            "email": m.user.email,
            "phone": m.user.phone,
            "active": m.active and m.user.active,
        }
        for m in await _owners(db, restaurant_id)
    ]
    return {**restaurant_out(restaurant), "owners": owners}


async def create_restaurant(db: AsyncSession, data: RestaurantCreate) -> dict:
    """Restaurant, its group (if new) and its owner are created in ONE transaction."""
    if data.slug in RESERVED_SLUGS:
        raise AppError(422, "SLUG_RESERVED", "That restaurant code is reserved")
    if data.group_id:
        group = await db.get(Group, data.group_id)
        if not group:
            raise not_found("Group")
    else:
        group = Group(name=data.name)
        db.add(group)

    restaurant = Restaurant(
        group=group, name=data.name, slug=data.slug, phone=data.phone, address=data.address
    )
    owner = User(
        name=data.owner.name,
        email=data.owner.email.lower() if data.owner.email else None,
        phone=clean_phone(data.owner.phone),
        password_hash=hash_password(data.owner.password),
    )
    db.add_all([
        restaurant,
        owner,
        Membership(user=owner, restaurant=restaurant, role=Role.owner, username=data.owner.username.lower()),
    ])
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise conflict_from(exc) from None
    return await restaurant_detail(db, restaurant.id)


async def list_restaurants(db: AsyncSession, group_id: UUID | None = None) -> list[dict]:
    stmt = select(Restaurant).order_by(Restaurant.name)
    if group_id:
        stmt = stmt.where(Restaurant.group_id == group_id)
    return [restaurant_out(r) for r in (await db.scalars(stmt)).unique().all()]


async def update_restaurant(db: AsyncSession, restaurant_id: UUID, data: RestaurantUpdate) -> dict:
    restaurant = await _get_restaurant(db, restaurant_id)
    _apply_status(restaurant, data)
    changes = data.model_dump(exclude_unset=True)
    for field in ("phone", "address"):
        if field in changes:
            setattr(restaurant, field, changes[field])
    await db.commit()
    return await restaurant_detail(db, restaurant_id)


async def reset_owner_password(
    db: AsyncSession, restaurant_id: UUID, password: str, user_id: UUID | None
) -> None:
    await _get_restaurant(db, restaurant_id)
    owners = await _owners(db, restaurant_id)
    if user_id:
        owners = [m for m in owners if m.user_id == user_id]
    if not owners:
        raise not_found("Owner")
    if len(owners) > 1:
        raise AppError(400, "OWNER_REQUIRED", "This restaurant has several owners; pass user_id")
    user = owners[0].user
    user.password_hash = hash_password(password)
    user.token_version += 1
    await db.commit()
