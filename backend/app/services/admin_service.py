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
from app.services import audit_service
from app.services.common import clean_phone, conflict_from

RESERVED_SLUGS = {"admin", "api", "r", "t", "b", "login", "logout", "app", "static", "assets", "health", "socket-io"}


def _apply_status(db: AsyncSession, obj: Group | Restaurant, data: StatusChange, actor_id: UUID | None) -> None:
    """Force-stop / activate. Takes effect on the very next request: every request re-checks status."""
    changes = data.model_dump(exclude_unset=True)
    if changes.get("name"):
        obj.name = changes["name"]
    if "active" in changes and changes["active"] is not None and changes["active"] != obj.active:
        obj.active = changes["active"]
        obj.status_changed_at = datetime.now(UTC)
        obj.status_reason = changes.get("reason")
        is_group = isinstance(obj, Group)
        audit_service.record(
            db, actor_id=actor_id, action="activate" if obj.active else "force_stop",
            entity="group" if is_group else "restaurant", entity_id=obj.id,
            group_id=obj.id if is_group else obj.group_id, restaurant_id=None if is_group else obj.id,
            detail={"reason": obj.status_reason or ""},
        )
    elif "reason" in changes:
        obj.status_reason = changes["reason"]


# ---------- groups ----------

async def create_group(db: AsyncSession, data: GroupCreate) -> Group:
    from app.services.chain_service import new_master
    owner, credentials = await new_master(db, data.name, data.owner.name)
    await db.flush()  # the owner of record exists before the group (CHECK owner_user_id IS NOT NULL)
    group = Group(name=data.name, kind="chain", owner_user_id=owner.id)
    db.add(group)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise conflict_from(exc) from None
    group.master_credentials = credentials  # shown once, in this response only
    return group


async def list_groups(db: AsyncSession) -> list[Group]:
    return list((await db.scalars(select(Group).where(Group.merged_into_id.is_(None)).order_by(Group.name))).all())


async def update_group(db: AsyncSession, group_id: UUID, data: StatusChange, actor_id: UUID | None = None) -> Group:
    """Deactivating a group force-stops every restaurant in the chain on their next request."""
    group = await db.get(Group, group_id)
    if not group:
        raise not_found("Group")
    _apply_status(db, group, data, actor_id)
    await db.commit()
    return group


# ---------- restaurants ----------

async def check_slug(db: AsyncSession, slug: str) -> None:
    """Restaurant codes are unique across live restaurants AND outlets saved for later."""
    from app.models import PendingOutlet

    if slug in RESERVED_SLUGS:
        raise AppError(422, "SLUG_RESERVED", "That restaurant code is reserved")
    taken = await db.scalar(select(Restaurant.id).where(Restaurant.slug == slug)) or await db.scalar(
        select(PendingOutlet.id).where(PendingOutlet.slug == slug))
    if taken:
        raise AppError(409, "SLUG_TAKEN", "That restaurant code is already taken")

def restaurant_out(r: Restaurant) -> dict:
    return {
        "id": r.id,
        "group_id": r.group_id,
        "group_name": r.group.name,
        "group_active": r.group.active,
        "group_kind": r.group.kind,
        "name": r.name,
        "slug": r.slug,
        "phone": r.phone,
        "address": r.address,
        "active": r.active,
        "status_reason": r.status_reason,
        "status_changed_at": r.status_changed_at,
        "subscription_plan": r.subscription_plan,
        "paid_until": r.paid_until,
        "subscription_note": r.subscription_note,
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
    """An independent venue: restaurant, its group and its owner in ONE transaction. Chain outlets are added from
    the chain (chain_service.add_outlet): they report to the chain's master owner and never get an owner of their
    own, so a group_id here is refused."""
    await check_slug(db, data.slug)
    if data.group_id:
        group = await db.get(Group, data.group_id)
        if not group or group.merged_into_id:
            raise not_found("Group")
        if group.kind == "independent":
            raise AppError(409, "INDEPENDENT_VENUE", "An independent venue has exactly one restaurant. "
                                                     "Link it into a chain first.")
        raise AppError(409, "USE_CHAIN_OUTLETS", "Add outlets from the chain's page: every outlet reports to the "
                                                 "chain's master owner.")
    owner = User(
        name=data.owner.name,
        email=data.owner.email.lower() if data.owner.email else None,
        phone=clean_phone(data.owner.phone),
        password_hash=hash_password(data.owner.password),
    )
    db.add(owner)
    try:
        await db.flush()  # the owner of record exists before the group (CHECK owner_user_id IS NOT NULL)
        group = Group(name=data.name, kind="independent", owner_user_id=owner.id)
        restaurant = Restaurant(group=group, name=data.name, slug=data.slug, phone=data.phone, address=data.address)
        db.add_all([group, restaurant, Membership(user=owner, restaurant=restaurant, role=Role.owner,
                                                  username=data.owner.username.lower())])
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


async def update_restaurant(
    db: AsyncSession, restaurant_id: UUID, data: RestaurantUpdate, actor_id: UUID | None = None
) -> dict:
    restaurant = await _get_restaurant(db, restaurant_id)
    _apply_status(db, restaurant, data, actor_id)
    changes = data.model_dump(exclude_unset=True)
    sub_fields = ("subscription_plan", "paid_until", "subscription_note")
    if any(f in changes for f in sub_fields):
        audit_service.record(
            db, actor_id=actor_id, action="subscription_update", entity="restaurant", entity_id=restaurant.id,
            restaurant_id=restaurant.id, group_id=restaurant.group_id,
            detail={f: str(changes[f]) for f in sub_fields if f in changes},
        )
    for field in ("phone", "address", *sub_fields):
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
