from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.deps import Principal
from app.errors import AppError, not_found
from app.models import MANAGER_MANAGEABLE, OWNER_MANAGEABLE, Membership, Role, StaffShift, User
from app.schemas.staff import StaffCreate, StaffUpdate
from app.security import hash_password
from app.services import audit_service
from app.services.common import clean_phone, conflict_from

# Tenant isolation lives HERE: every query filters by principal.restaurant_id.
# The database does not filter rows for us. Never query Membership/User without that filter.


def to_out(m: Membership) -> dict:
    u = m.user
    return {
        "user_id": u.id,
        "name": u.name,
        "username": m.username,
        "email": u.email,
        "phone": u.phone,
        "role": m.role,
        "active": m.active,
        "on_duty": m.on_duty,
        "on_duty_changed_at": m.on_duty_changed_at,
        "last_login_at": u.last_login_at,
        "created_at": m.created_at,
    }


def _assert_can_manage(principal: Principal, role: Role) -> None:
    """Blueprint §3.2: Owner creates Managers, Manager creates Cashier, Kitchen, Waiter. The owner can also
    manage floor staff (user decision, 2026-12-07); nobody but the super admin manages owners."""
    if principal.role == Role.owner.value and role in OWNER_MANAGEABLE:
        return
    if principal.role == Role.manager.value and role in MANAGER_MANAGEABLE:
        return
    raise AppError(403, "FORBIDDEN", "You cannot manage staff with this role")


def _audit(principal: Principal, action: str, user_id: UUID, **detail) -> None:
    audit_service.record(
        principal.session, actor_id=principal.user.id, action=action, entity="user", entity_id=user_id,
        restaurant_id=principal.restaurant_id, detail={k: str(v) for k, v in detail.items()},
    )


async def _get_membership(principal: Principal, user_id: UUID) -> Membership:
    membership = await principal.session.scalar(
        select(Membership).where(
            Membership.user_id == user_id, Membership.restaurant_id == principal.restaurant_id
        )
    )
    if not membership:
        raise not_found("Staff member")
    return membership


async def _assert_phone_free(principal: Principal, phone: str | None, exclude_user: UUID | None = None):
    """Phone is a login identifier inside a restaurant, so it must be unique there."""
    if not phone:
        return
    stmt = (
        select(Membership.id)
        .join(User, User.id == Membership.user_id)
        .where(Membership.restaurant_id == principal.restaurant_id, User.phone == phone)
    )
    if exclude_user:
        stmt = stmt.where(User.id != exclude_user)
    if await principal.session.scalar(stmt):
        raise AppError(409, "PHONE_TAKEN", "That phone number is already used in this restaurant")


async def list_staff(principal: Principal, on_duty: bool | None = None) -> list[dict]:
    stmt = select(Membership).where(Membership.restaurant_id == principal.restaurant_id)
    if on_duty is not None:
        stmt = stmt.where(Membership.on_duty.is_(on_duty), Membership.active.is_(True))
    rows = (await principal.session.scalars(stmt)).all()
    order = list(Role)
    rows = sorted(rows, key=lambda m: (order.index(m.role) * -1, m.user.name.lower()))
    return [to_out(m) for m in rows]


async def get_staff(principal: Principal, user_id: UUID) -> dict:
    return to_out(await _get_membership(principal, user_id))


async def create_staff(principal: Principal, data: StaffCreate) -> dict:
    _assert_can_manage(principal, data.role)
    session = principal.session
    phone = clean_phone(data.phone)
    await _assert_phone_free(principal, phone)
    user = User(
        name=data.name,
        email=data.email.lower() if data.email else None,
        phone=phone,
        password_hash=hash_password(data.password),
        created_by_id=principal.user.id,
    )
    membership = Membership(
        user=user, restaurant_id=principal.restaurant_id, role=data.role, username=data.username.lower()
    )
    session.add_all([user, membership])
    try:
        await session.flush()
        _audit(principal, "staff.create", user.id, role=data.role.value)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise conflict_from(exc) from None
    return to_out(membership)


async def update_staff(principal: Principal, user_id: UUID, data: StaffUpdate) -> dict:
    session = principal.session
    membership = await _get_membership(principal, user_id)
    changes = data.model_dump(exclude_unset=True)
    is_self = user_id == principal.user.id
    # Self checks first, so the answer is the clear 400 rather than a 403.
    if is_self and changes.get("role") is not None and changes["role"] != membership.role:
        raise AppError(400, "CANNOT_CHANGE_OWN_ROLE", "You cannot change your own role")
    if is_self and changes.get("active") is False:
        raise AppError(400, "CANNOT_DEACTIVATE_SELF", "You cannot deactivate yourself")
    _assert_can_manage(principal, membership.role)

    if changes.get("role") is not None and changes["role"] != membership.role:
        _assert_can_manage(principal, changes["role"])
        _audit(principal, "staff.role_change", user_id, old=membership.role.value, new=changes["role"].value)
        membership.role = changes["role"]
    if changes.get("active") is not None and changes["active"] != membership.active:
        membership.active = changes["active"]
        _audit(principal, "staff.activate" if membership.active else "staff.deactivate", user_id)
        if not membership.active:
            if membership.on_duty:
                _record_shift(principal, membership, False)
            membership.on_duty = False
            membership.user.token_version += 1  # drop existing sessions (and sockets, step 4)
    if changes.get("name"):
        membership.user.name = changes["name"]
    if "phone" in changes:
        phone = clean_phone(changes["phone"])
        await _assert_phone_free(principal, phone, exclude_user=user_id)
        membership.user.phone = phone
    await session.commit()
    return to_out(membership)


async def set_duty(principal: Principal, user_id: UUID, on_duty: bool) -> dict:
    """Owner or Manager toggles any floor staff member Online/Offline (managers set their own via /me)."""
    membership = await _get_membership(principal, user_id)
    if membership.role not in MANAGER_MANAGEABLE:
        raise AppError(403, "FORBIDDEN", "Only floor staff shifts can be toggled")
    return await _apply_duty(principal, membership, on_duty)


async def set_own_duty(principal: Principal, on_duty: bool) -> dict:
    """Blueprint §2 Waiter: staff start and end their own shift."""
    return await _apply_duty(principal, await _get_membership(principal, principal.user.id), on_duty)


def _record_shift(principal: Principal, membership: Membership, on_duty: bool) -> None:
    principal.session.add(
        StaffShift(
            restaurant_id=principal.restaurant_id, user_id=membership.user_id,
            status="online" if on_duty else "offline", changed_by=principal.user.id,
        )
    )


async def _apply_duty(principal: Principal, membership: Membership, on_duty: bool) -> dict:
    if not membership.active:
        raise AppError(400, "STAFF_INACTIVE", "Inactive staff cannot be put online")
    if membership.on_duty != on_duty:
        membership.on_duty = on_duty
        membership.on_duty_changed_at = datetime.now(UTC)
        _record_shift(principal, membership, on_duty)
        await principal.session.commit()
    return to_out(membership)


async def list_shifts(principal: Principal, user_id: UUID | None = None, limit: int = 100) -> list[dict]:
    stmt = (
        select(StaffShift, User.name)
        .join(User, User.id == StaffShift.user_id)
        .where(StaffShift.restaurant_id == principal.restaurant_id)
        .order_by(StaffShift.changed_at.desc())
        .limit(limit)
    )
    if user_id:
        stmt = stmt.where(StaffShift.user_id == user_id)
    rows = (await principal.session.execute(stmt)).all()
    return [
        {"user_id": s.user_id, "name": name, "status": s.status, "changed_by": s.changed_by,
         "changed_at": s.changed_at}
        for s, name in rows
    ]


async def reset_password(principal: Principal, user_id: UUID, password: str) -> None:
    membership = await _get_membership(principal, user_id)
    _assert_can_manage(principal, membership.role)
    membership.user.password_hash = hash_password(password)
    membership.user.token_version += 1
    _audit(principal, "staff.reset_password", user_id)
    await principal.session.commit()
