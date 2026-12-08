"""Super admin: enterprise chains and independent venues, kept apart.

Chains: a master chain name and a chain owner, then any number of outlets, each provisioned now or saved as a
pending outlet for later. Every structural change (created, outlet added / provisioned / removed from pending,
venue re-linked, chain merged) bumps the chain's version and stores a snapshot of its outlets, so the history of
the hierarchy is never lost. Re-linking and merging only move restaurants between groups: menus, bills, staff,
customers and stock are keyed by restaurant and move with them untouched.

Independent venues: one restaurant, one owner, its own settlement details; stored as a group of kind
"independent" that can never hold a second restaurant (it must be linked into a chain instead).
"""
import re
import secrets
import string
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import AppError, not_found
from app.models import Bill, ChainVersion, Group, Membership, PendingOutlet, Restaurant, Role, User
from app.security import hash_password
from app.services import audit_service
from app.services.admin_service import _apply_status, check_slug, update_restaurant
from app.services.common import clean_phone, conflict_from
from app.utils.time import today_ist

SETTLEMENT = ("legal_name", "gstin", "billing_email", "settlement_upi")


# ---------- master owner credentials ----------
MASTER_USERNAME = "owner"  # the master's username at every outlet of their chain; nobody else may hold it there
_ALNUM = string.ascii_letters + string.digits


def generate_password(length: int = 14) -> str:
    """Cryptographically random, letters and digits only (easy to read out), always mixed case + a digit."""
    while True:
        pw = "".join(secrets.choice(_ALNUM) for _ in range(length))
        if any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw):
            return pw


def master_login_id(chain_name: str) -> str:
    """`Demo Hospitality` -> `demo_hospitality_master`: lowercase, anything but a-z0-9 becomes one underscore."""
    base = re.sub(r"[^a-z0-9]+", "_", chain_name.lower()).strip("_")[:60] or "chain"
    return f"{base}_master"


async def _free_login_id(db: AsyncSession, chain_name: str) -> str:
    base = master_login_id(chain_name)
    taken = set(await db.scalars(select(User.login_id).where(User.login_id.like(f"{base}%"))))
    login_id, n = base, 1
    while login_id in taken:
        n += 1
        login_id = f"{base}{n}"
    return login_id


async def new_master(db: AsyncSession, chain_name: str, display_name: str | None) -> tuple[User, dict]:
    """A chain's master owner: derived ID, username `owner`, generated password. Returns the user (added, not
    flushed) and the credentials to show once."""
    password = generate_password()
    user = User(name=(display_name or "").strip() or f"{chain_name} master owner"[:120],
                login_id=await _free_login_id(db, chain_name), password_hash=hash_password(password))
    db.add(user)
    return user, {"login_id": user.login_id, "username": MASTER_USERNAME, "password": password}


async def reset_master_password(db: AsyncSession, chain_id: UUID, actor_id: UUID | None) -> dict:
    """A new generated password for the chain's master owner (signs out their open sessions)."""
    g = await _chain(db, chain_id, lock=True)
    user = await db.get(User, g.owner_user_id)
    password = generate_password()
    user.password_hash = hash_password(password)
    user.token_version += 1
    if not user.login_id:
        user.login_id = await _free_login_id(db, g.name)
    audit_service.record(db, actor_id=actor_id, action="chain.master_password_reset", entity="group",
                         entity_id=g.id, group_id=g.id, detail={"login_id": user.login_id})
    await _commit(db)
    return {"login_id": user.login_id, "username": MASTER_USERNAME, "password": password}


async def claim_master_username(db: AsyncSession, restaurant_id: UUID, master_id: UUID,
                                rename: dict[UUID, str] | None = None) -> None:
    """Make `owner` the master's username at this outlet: anyone else holding it moves to `rename[user]` (a
    sub-owner's own name) or a free `owner-old`."""
    rows = (await db.scalars(select(Membership).where(Membership.restaurant_id == restaurant_id))).all()
    holder = next((m for m in rows if m.username == MASTER_USERNAME), None)
    if holder and holder.user_id == master_id:
        return
    if holder:
        holder.username = await _free_username(db, restaurant_id, (rename or {}).get(holder.user_id, "owner-old"))
        await db.flush()
    mine = next((m for m in rows if m.user_id == master_id), None)
    if mine:
        mine.username = MASTER_USERNAME
        await db.flush()


def _new_user(owner) -> User:
    return User(name=owner.name, email=owner.email.lower() if owner.email else None,
                phone=clean_phone(owner.phone), password_hash=hash_password(owner.password))


async def _commit(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise conflict_from(exc) from None


async def _free_username(db: AsyncSession, restaurant_id: UUID, base: str) -> str:
    taken = set(await db.scalars(select(Membership.username).where(Membership.restaurant_id == restaurant_id)))
    name, n = base, 1
    while name in taken:
        n += 1
        name = f"{base}{n}"[:30]
    return name


# ---------- chains ----------

async def _chain(db: AsyncSession, chain_id: UUID, lock: bool = False) -> Group:
    q = select(Group).where(Group.id == chain_id, Group.kind == "chain", Group.merged_into_id.is_(None))
    g = await db.scalar(q.with_for_update() if lock else q)
    if not g:
        raise not_found("Chain")
    return g


async def _snapshot(db: AsyncSession, g: Group) -> dict:
    await db.flush()
    outlets = (await db.execute(select(Restaurant.id, Restaurant.name, Restaurant.slug, Restaurant.active)
                                .where(Restaurant.group_id == g.id).order_by(Restaurant.name))).all()
    pending = (await db.execute(select(PendingOutlet.name, PendingOutlet.slug)
                                .where(PendingOutlet.group_id == g.id).order_by(PendingOutlet.name))).all()
    return {"name": g.name, "outlets": [{"id": str(i), "name": n, "slug": s, "active": a} for i, n, s, a in outlets],
            "pending": [{"name": n, "slug": s} for n, s in pending]}


async def _version(db: AsyncSession, g: Group, action: str, summary: str, actor_id: UUID | None,
                   first: bool = False) -> None:
    if not first:
        g.version += 1
    db.add(ChainVersion(group_id=g.id, version=g.version, action=action, summary=summary[:300],
                        snapshot=await _snapshot(db, g), actor_id=actor_id))
    audit_service.record(db, actor_id=actor_id, action=f"chain.{action}", entity="group", entity_id=g.id,
                         group_id=g.id, detail={"version": g.version, "summary": summary[:200]})


async def _chain_owner(db: AsyncSession, g: Group) -> tuple[UUID, str]:
    """The chain's master owner (owner of record, never NULL) and their username, always `owner`."""
    if not g.owner_user_id:
        raise AppError(422, "OWNER_REQUIRED", "This chain has no owner yet")
    return g.owner_user_id, MASTER_USERNAME


async def _grant_owner(db: AsyncSession, g: Group, r: Restaurant, owner: tuple[UUID, str] | None = None) -> None:
    user_id, username = owner or await _chain_owner(db, g)
    existing = await db.scalar(select(Membership).where(Membership.user_id == user_id,
                                                        Membership.restaurant_id == r.id))
    if existing:  # the master always holds an active owner membership at every outlet (DB-enforced)
        existing.role, existing.active = Role.owner, True
    else:
        db.add(Membership(user_id=user_id, restaurant_id=r.id, role=Role.owner,
                          username=await _free_username(db, r.id, username)))
    await db.flush()
    if user_id == g.owner_user_id:
        await claim_master_username(db, r.id, user_id)


async def _provision(db: AsyncSession, g: Group, o, owner: tuple[UUID, str] | None = None) -> Restaurant:
    r = Restaurant(group_id=g.id, name=o.name, slug=o.slug, phone=o.phone, address=o.address)
    db.add(r)
    await db.flush()
    await _grant_owner(db, g, r, owner)
    return r


def _chain_row(g: Group, counts: dict, owner: tuple | None) -> dict:
    return {"id": g.id, "name": g.name, "active": g.active, "status_reason": g.status_reason, "version": g.version,
            "outlets": counts.get("outlets", 0), "active_outlets": counts.get("active", 0),
            "pending_outlets": counts.get("pending", 0), "owner_name": owner[0] if owner else None,
            "owner_username": owner[1] if owner else None, "created_at": g.created_at,
            **{f: getattr(g, f) for f in SETTLEMENT}}


async def _counts(db: AsyncSession, ids: list[UUID]) -> dict:
    out = {i: {} for i in ids}
    for gid, n, active in (await db.execute(
            select(Restaurant.group_id, func.count(), func.count().filter(Restaurant.active.is_(True)))
            .where(Restaurant.group_id.in_(ids)).group_by(Restaurant.group_id))).all():
        out[gid].update(outlets=n, active=active)
    for gid, n in (await db.execute(select(PendingOutlet.group_id, func.count())
                                    .where(PendingOutlet.group_id.in_(ids)).group_by(PendingOutlet.group_id))).all():
        out[gid]["pending"] = n
    return out


async def _owner_names(db: AsyncSession, groups: list[Group]) -> dict:
    ids = [g.owner_user_id for g in groups if g.owner_user_id]
    users = {u.id: u for u in await db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
    usernames = dict((await db.execute(select(Membership.user_id, func.min(Membership.username))
                                       .where(Membership.user_id.in_(ids), Membership.role == Role.owner)
                                       .group_by(Membership.user_id))).all()) if ids else {}
    return {g.id: (users[g.owner_user_id].name, usernames.get(g.owner_user_id))
            for g in groups if g.owner_user_id in users}


async def list_chains(db: AsyncSession) -> list[dict]:
    groups = list(await db.scalars(select(Group).where(Group.kind == "chain", Group.merged_into_id.is_(None))
                                   .order_by(Group.name)))
    counts = await _counts(db, [g.id for g in groups])
    owners = await _owner_names(db, groups)
    return [_chain_row(g, counts[g.id], owners.get(g.id)) for g in groups]


async def chain_detail(db: AsyncSession, chain_id: UUID) -> dict:
    g = await _chain(db, chain_id)
    counts = await _counts(db, [g.id])
    owners = await _owner_names(db, [g])
    outlets = await db.scalars(select(Restaurant).where(Restaurant.group_id == g.id).order_by(Restaurant.name))
    pending = await db.scalars(select(PendingOutlet).where(PendingOutlet.group_id == g.id)
                               .order_by(PendingOutlet.created_at))
    versions = await db.scalars(select(ChainVersion).where(ChainVersion.group_id == g.id)
                                .order_by(ChainVersion.version.desc()).limit(50))
    return {**_chain_row(g, counts[g.id], owners.get(g.id)),
            "outlet_list": [{c: getattr(r, c) for c in ("id", "name", "slug", "phone", "address", "active",
                                                         "status_reason", "subscription_plan", "paid_until",
                                                         "created_at")} for r in outlets],
            "pending_list": list(pending), "versions": list(versions)}


async def create_chain(db: AsyncSession, data, actor_id: UUID | None) -> dict:
    slugs = [o.slug for o in data.outlets]
    if len(set(slugs)) != len(slugs):
        raise AppError(422, "SLUG_DUPLICATE", "Each outlet needs its own restaurant code")
    for s in slugs:
        await check_slug(db, s)
    owner, credentials = await new_master(db, data.name, data.owner.name)
    await db.flush()  # the master owner exists before the chain (CHECK owner_user_id IS NOT NULL)
    g = Group(name=data.name, kind="chain", owner_user_id=owner.id, **{f: getattr(data, f) for f in SETTLEMENT})
    db.add(g)
    await db.flush()
    live, pending = {}, {}
    for o in data.outlets:
        if o.provision_now:
            live[o.slug] = (await _provision(db, g, o, (owner.id, MASTER_USERNAME))).id
        else:
            po = PendingOutlet(group_id=g.id, name=o.name, slug=o.slug, phone=o.phone, address=o.address,
                               note=o.note, created_by=actor_id)
            db.add(po)
            await db.flush()
            pending[o.slug] = po.id
    now, later = len(live), len(pending)
    if data.sub_owners:
        from app.services import ownership_service  # allocation matrix: sub-owners and their outlets
        await ownership_service.allocate_at_creation(db, g, data.sub_owners, live, pending, actor_id)
    await _version(db, g, "created", f"Chain created with {now} outlet(s) live and {later} pending", actor_id,
                   first=True)
    await _commit(db)
    return {**await chain_detail(db, g.id), "master_credentials": credentials}


async def update_chain(db: AsyncSession, chain_id: UUID, data, actor_id: UUID | None) -> dict:
    g = await _chain(db, chain_id, lock=True)
    old_name = g.name
    _apply_status(db, g, data, actor_id)
    changes = data.model_dump(exclude_unset=True)
    for f in SETTLEMENT:
        if f in changes:
            setattr(g, f, changes[f])
    if any(f in changes for f in SETTLEMENT):
        audit_service.record(db, actor_id=actor_id, action="chain.settlement_updated", entity="group",
                             entity_id=g.id, group_id=g.id, detail={"fields": [f for f in SETTLEMENT if f in changes]})
    if g.name != old_name:
        await _version(db, g, "renamed", f"Renamed from {old_name} to {g.name}", actor_id)
    await _commit(db)
    return await chain_detail(db, g.id)


async def add_outlet(db: AsyncSession, chain_id: UUID, o, actor_id: UUID | None) -> dict:
    g = await _chain(db, chain_id, lock=True)
    await check_slug(db, o.slug)
    if o.provision_now:
        await _provision(db, g, o)
        await _version(db, g, "outlet_added", f"Outlet {o.name} ({o.slug}) provisioned", actor_id)
    else:
        db.add(PendingOutlet(group_id=g.id, name=o.name, slug=o.slug, phone=o.phone, address=o.address,
                             note=o.note, created_by=actor_id))
        await _version(db, g, "outlet_pending", f"Outlet {o.name} ({o.slug}) saved for later", actor_id)
    await _commit(db)
    return await chain_detail(db, g.id)


async def _pending(db: AsyncSession, g: Group, pending_id: UUID) -> PendingOutlet:
    po = await db.scalar(select(PendingOutlet).where(PendingOutlet.id == pending_id,
                                                     PendingOutlet.group_id == g.id))
    if not po:
        raise not_found("Pending outlet")
    return po


async def provision_pending(db: AsyncSession, chain_id: UUID, pending_id: UUID, actor_id: UUID | None) -> dict:
    g = await _chain(db, chain_id, lock=True)
    po = await _pending(db, g, pending_id)
    allocated_to = po.sub_owner_id
    await db.delete(po)
    await db.flush()
    await check_slug(db, po.slug)
    r = await _provision(db, g, po)
    from app.services import ownership_service
    await ownership_service.on_provision(db, g, allocated_to, r)
    await _version(db, g, "outlet_provisioned", f"Pending outlet {po.name} ({po.slug}) is now live", actor_id)
    await _commit(db)
    return await chain_detail(db, g.id)


async def drop_pending(db: AsyncSession, chain_id: UUID, pending_id: UUID, actor_id: UUID | None) -> dict:
    g = await _chain(db, chain_id, lock=True)
    po = await _pending(db, g, pending_id)
    await db.delete(po)
    await _version(db, g, "pending_removed", f"Pending outlet {po.name} ({po.slug}) removed", actor_id)
    await _commit(db)
    return await chain_detail(db, g.id)


async def relink(db: AsyncSession, chain_id: UUID, restaurant_id: UUID, actor_id: UUID | None) -> dict:
    """Bring an existing restaurant (independent venue or another chain's outlet) into this chain. Its data stays
    keyed to the restaurant; its old owner keeps it as a sub-owner and the chain owner gets access."""
    g = await _chain(db, chain_id, lock=True)
    r = await db.scalar(select(Restaurant).where(Restaurant.id == restaurant_id).with_for_update(of=Restaurant))
    if not r:
        raise not_found("Restaurant")
    if r.group_id == g.id:
        raise AppError(409, "ALREADY_IN_CHAIN", f"{r.name} is already an outlet of {g.name}")
    source = await db.get(Group, r.group_id)
    from app.services import ownership_service
    previous_owner = await ownership_service.detach(db, r)  # they keep it as a sub-owner here
    r.group_id = g.id
    await _grant_owner(db, g, r)
    await ownership_service.attach(db, g, r, previous_owner, source.name)
    if source.kind == "independent":
        source.merged_into_id = g.id  # archived with its settlement details and WhatsApp key: nothing deleted
        what = f"Independent venue {r.name} linked in"
    else:
        await _version(db, source, "outlet_moved_out", f"Outlet {r.name} moved to chain {g.name}", actor_id)
        what = f"Outlet {r.name} moved in from chain {source.name}"
    await _version(db, g, "relinked", what, actor_id)
    await _commit(db)
    return await chain_detail(db, g.id)


async def merge(db: AsyncSession, chain_id: UUID, source_id: UUID, actor_id: UUID | None) -> dict:
    """Fold another chain (all outlets + pending outlets) into this one. The source chain is archived, with its
    version history, settlement details and WhatsApp key kept."""
    if chain_id == source_id:
        raise AppError(422, "SAME_CHAIN", "Choose a different chain to merge in")
    g = await _chain(db, chain_id, lock=True)
    source = await _chain(db, source_id, lock=True)
    owner = await _chain_owner(db, g)
    moved = list(await db.scalars(select(Restaurant).where(Restaurant.group_id == source.id)))
    from app.services import ownership_service
    for r in moved:
        previous_owner = await ownership_service.detach(db, r)  # source sub-owner, else source master
        r.group_id = g.id
        await _grant_owner(db, g, r, owner)
        await ownership_service.attach(db, g, r, previous_owner, source.name)
    pend = list(await db.scalars(select(PendingOutlet).where(PendingOutlet.group_id == source.id)))
    for po in pend:
        po.group_id = g.id
        po.sub_owner_id = None  # allocations of the old chain do not carry over to outlets not yet open
    await _version(db, source, "merged_away", f"Merged into chain {g.name}", actor_id)
    source.merged_into_id = g.id
    await _version(db, g, "merged", f"Chain {source.name} merged in: {len(moved)} outlet(s), {len(pend)} pending",
                   actor_id)
    await _commit(db)
    return await chain_detail(db, g.id)


async def governance(db: AsyncSession, chain_id: UUID) -> dict:
    """Super admin view of a chain's outlets: governance only (status, subscription, logins, last activity).
    No sales, costs or profit: the consolidated ledger belongs to the chain owner's dashboard."""
    g = await _chain(db, chain_id)
    today = today_ist()
    outlets = (await db.scalars(select(Restaurant).where(Restaurant.group_id == g.id)
                                .order_by(Restaurant.name))).all()
    ids = [r.id for r in outlets]
    logins = dict((await db.execute(
        select(Membership.restaurant_id, func.count()).where(Membership.restaurant_id.in_(ids),
                                                             Membership.active.is_(True))
        .group_by(Membership.restaurant_id))).all()) if ids else {}
    last = dict((await db.execute(
        select(Bill.restaurant_id, func.max(Bill.created_at)).where(Bill.restaurant_id.in_(ids))
        .group_by(Bill.restaurant_id))).all()) if ids else {}
    rows = [{"restaurant_id": r.id, "name": r.name, "slug": r.slug, "status": "active" if r.active else "stopped",
             "status_reason": r.status_reason, "subscription_plan": r.subscription_plan, "paid_until": r.paid_until,
             "subscription_overdue": bool(r.paid_until and r.paid_until < today),
             "staff_logins": int(logins.get(r.id, 0)), "last_sale_at": last.get(r.id)} for r in outlets]
    for po in await db.scalars(select(PendingOutlet).where(PendingOutlet.group_id == g.id)
                               .order_by(PendingOutlet.name)):
        rows.append({"restaurant_id": None, "name": po.name, "slug": po.slug, "status": "pending",
                     "status_reason": None, "subscription_plan": None, "paid_until": None,
                     "subscription_overdue": False, "staff_logins": 0, "last_sale_at": None})
    return {"chain_id": g.id, "chain_active": g.active, "rows": rows,
            "outlets": len(outlets), "stopped": sum(1 for r in outlets if not r.active),
            "overdue": sum(1 for x in rows if x["subscription_overdue"])}


# ---------- independent venues ----------

async def _independent(db: AsyncSession, restaurant_id: UUID) -> tuple[Restaurant, Group]:
    row = (await db.execute(select(Restaurant, Group).join(Group, Group.id == Restaurant.group_id)
                            .where(Restaurant.id == restaurant_id, Group.kind == "independent",
                                   Group.merged_into_id.is_(None)))).first()
    if not row:
        raise not_found("Independent venue")
    return row[0], row[1]


async def _independent_out(db: AsyncSession, r: Restaurant, g: Group) -> dict:
    owner = (await db.execute(select(User.name, User.email, Membership.username)
                              .join(Membership, Membership.user_id == User.id)
                              .where(Membership.restaurant_id == r.id, Membership.role == Role.owner)
                              .order_by(Membership.created_at).limit(1))).first()
    return {"id": r.id, "name": r.name, "slug": r.slug, "phone": r.phone, "address": r.address,
            "active": r.active and g.active, "status_reason": r.status_reason or g.status_reason,
            "subscription_plan": r.subscription_plan, "paid_until": r.paid_until,
            "subscription_note": r.subscription_note, "created_at": r.created_at,
            "owner_name": owner[0] if owner else None, "owner_email": owner[1] if owner else None,
            "owner_username": owner[2] if owner else None, **{f: getattr(g, f) for f in SETTLEMENT}}


async def list_independents(db: AsyncSession) -> list[dict]:
    rows = (await db.execute(select(Restaurant, Group).join(Group, Group.id == Restaurant.group_id)
                             .where(Group.kind == "independent", Group.merged_into_id.is_(None))
                             .order_by(Restaurant.name))).all()
    return [await _independent_out(db, r, g) for r, g in rows]


async def create_independent(db: AsyncSession, data, actor_id: UUID | None) -> dict:
    await check_slug(db, data.slug)
    owner = _new_user(data.owner)
    db.add(owner)
    await db.flush()  # the owner of record exists before the venue's group (CHECK owner_user_id IS NOT NULL)
    g = Group(name=data.name, kind="independent", owner_user_id=owner.id,
              **{f: getattr(data, f) for f in SETTLEMENT})
    r = Restaurant(group=g, name=data.name, slug=data.slug, phone=data.phone, address=data.address)
    db.add_all([g, r, Membership(user=owner, restaurant=r, role=Role.owner, username=data.owner.username.lower())])
    await db.flush()
    audit_service.record(db, actor_id=actor_id, action="independent.created", entity="restaurant", entity_id=r.id,
                         restaurant_id=r.id, group_id=g.id, detail={"name": r.name})
    await _commit(db)
    return await _independent_out(db, r, g)


async def update_independent(db: AsyncSession, restaurant_id: UUID, data, actor_id: UUID | None) -> dict:
    r, g = await _independent(db, restaurant_id)
    await update_restaurant(db, restaurant_id, data, actor_id)  # status, name, phone, address, subscription
    changes = data.model_dump(exclude_unset=True)
    if changes.get("name"):
        g.name = changes["name"]
    for f in SETTLEMENT:
        if f in changes:
            setattr(g, f, changes[f])
    if any(f in changes for f in SETTLEMENT):
        audit_service.record(db, actor_id=actor_id, action="independent.settlement_updated", entity="restaurant",
                             entity_id=r.id, restaurant_id=r.id, group_id=g.id,
                             detail={"fields": [f for f in SETTLEMENT if f in changes]})
    await _commit(db)
    r, g = await _independent(db, restaurant_id)
    return await _independent_out(db, r, g)
