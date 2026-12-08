"""Hierarchical chain ownership (super admin): one master owner, any number of regional / sub-owners.

  master owner  groups.owner_user_id: owner access to EVERY outlet of the chain, sees the whole chain.
  sub-owner     chain_sub_owners row: owner access ONLY to the outlets assigned in outlet_scopes (at most one
                sub-owner per outlet), sees only those. A pending outlet can be allocated before it opens.
  manager       one outlet, day-to-day (unchanged).

Access follows the allocation: after every change sync_owners() makes the owner memberships of the touched
outlets exactly {master} + {that outlet's sub-owner}; any other owner membership is deactivated, which ends that
person's session on that outlet at their next request (deps.get_principal checks membership.active). Bills, stock,
customers and staff stay keyed to the outlet, so re-scoping never moves or recreates tenant data.
"""
import re
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import AppError, not_found
from app.models import ChainSubOwner, Group, Membership, OutletScope, PendingOutlet, Restaurant, Role, User
from app.services import audit_service, chain_service


async def _sub_owner(db: AsyncSession, g: Group, sub_owner_id: UUID) -> ChainSubOwner:
    s = await db.scalar(select(ChainSubOwner).where(ChainSubOwner.id == sub_owner_id,
                                                    ChainSubOwner.group_id == g.id))
    if not s:
        raise not_found("Sub-owner")
    return s


async def _username_free_in_chain(db: AsyncSession, g: Group, username: str, user_id: UUID | None = None) -> None:
    if username == chain_service.MASTER_USERNAME:
        raise AppError(409, "USERNAME_RESERVED", "The username owner belongs to the chain's master owner; "
                                                 "give the sub-owner their own")
    taken = await db.scalar(
        select(Restaurant.name).join(Membership, Membership.restaurant_id == Restaurant.id)
        .where(Restaurant.group_id == g.id, Membership.username == username,
               *( [Membership.user_id != user_id] if user_id else []))
        .limit(1))
    if taken:
        raise AppError(409, "USERNAME_TAKEN", f"The username {username} is already used at {taken}")


async def sync_owners(db: AsyncSession, g: Group, restaurant_ids: list[UUID]) -> None:
    """Owner memberships of these outlets := {master} + {assigned sub-owner}. Nobody else keeps owner access."""
    if g.kind != "chain" or not restaurant_ids:
        return
    await db.flush()
    master = (await chain_service._chain_owner(db, g)) if g.owner_user_id else None
    scoped = dict((await db.execute(
        select(OutletScope.restaurant_id, ChainSubOwner)
        .join(ChainSubOwner, ChainSubOwner.id == OutletScope.sub_owner_id)
        .where(OutletScope.restaurant_id.in_(restaurant_ids)))).all())
    for rid in restaurant_ids:
        want: dict[UUID, str] = {}
        if master:
            want[master[0]] = master[1]
        if rid in scoped:
            want[scoped[rid].user_id] = scoped[rid].username
        rows = (await db.scalars(select(Membership).where(Membership.restaurant_id == rid))).all()
        have = {m.user_id: m for m in rows}
        for m in rows:
            if m.role == Role.owner and m.active and m.user_id not in want:
                m.active = False
        for user_id, username in want.items():
            m = have.get(user_id)
            if m:
                m.role, m.active = Role.owner, True
            else:
                db.add(Membership(user_id=user_id, restaurant_id=rid, role=Role.owner,
                                  username=await chain_service._free_username(db, rid, username)))
        await db.flush()
        if master:  # `owner` is the master's at every outlet; a sub-owner holding it moves to their own name
            await chain_service.claim_master_username(
                db, rid, master[0], {scoped[rid].user_id: scoped[rid].username} if rid in scoped else None)
        if rid in scoped:  # the sub-owner signs in with their sub-owner name at every outlet they run
            mine = await db.scalar(select(Membership).where(Membership.restaurant_id == rid,
                                                            Membership.user_id == scoped[rid].user_id))
            if mine and mine.username != scoped[rid].username:
                mine.username = await chain_service._free_username(db, rid, scoped[rid].username)
                await db.flush()
    await db.flush()


def _audit(db: AsyncSession, g: Group, actor_id, action: str, detail: dict) -> None:
    audit_service.record(db, actor_id=actor_id, action=f"chain.{action}", entity="group", entity_id=g.id,
                         group_id=g.id, detail=detail)


async def ownership(db: AsyncSession, chain_id: UUID) -> dict:
    """The allocation matrix: master, sub-owners, and which sub-owner every outlet (live or pending) answers to."""
    g = await chain_service._chain(db, chain_id)
    master = await db.get(User, g.owner_user_id) if g.owner_user_id else None
    master_username = (await chain_service._chain_owner(db, g))[1] if master else None
    subs = (await db.execute(select(ChainSubOwner, User).join(User, User.id == ChainSubOwner.user_id)
                             .where(ChainSubOwner.group_id == g.id).order_by(ChainSubOwner.created_at))).all()
    scopes = dict((await db.execute(select(OutletScope.restaurant_id, OutletScope.sub_owner_id)
                                    .where(OutletScope.group_id == g.id))).all())
    outlets = (await db.scalars(select(Restaurant).where(Restaurant.group_id == g.id).order_by(Restaurant.name))).all()
    pending = (await db.scalars(select(PendingOutlet).where(PendingOutlet.group_id == g.id)
                                .order_by(PendingOutlet.name))).all()
    return {
        "chain_id": g.id, "chain_name": g.name,
        "master": {"user_id": master.id, "name": master.name, "username": master_username,
                   "login_id": master.login_id} if master else None,
        "sub_owners": [{"id": s.id, "user_id": u.id, "name": u.name, "username": s.username, "region": s.region,
                        "active": u.active,
                        "restaurant_ids": [rid for rid, sid in scopes.items() if sid == s.id],
                        "pending_ids": [p.id for p in pending if p.sub_owner_id == s.id]} for s, u in subs],
        "outlets": [{"id": r.id, "name": r.name, "slug": r.slug, "active": r.active, "pending": False,
                     "sub_owner_id": scopes.get(r.id)} for r in outlets]
                   + [{"id": p.id, "name": p.name, "slug": p.slug, "active": False, "pending": True,
                       "sub_owner_id": p.sub_owner_id} for p in pending],
    }


async def _apply(db: AsyncSession, g: Group, sub: ChainSubOwner | None, restaurant_ids: list[UUID],
                 pending_ids: list[UUID]) -> tuple[list[str], set[UUID]]:
    """Point these outlets at `sub` (None = run by the master owner only). Returns the names changed and the
    live outlet ids touched (to sync)."""
    outlets = {r.id: r for r in await db.scalars(select(Restaurant).where(Restaurant.id.in_(restaurant_ids)))} \
        if restaurant_ids else {}
    for rid in restaurant_ids:
        if rid not in outlets or outlets[rid].group_id != g.id:
            raise AppError(422, "NOT_IN_CHAIN", "Every outlet must belong to this chain")
    pend = {p.id: p for p in await db.scalars(select(PendingOutlet).where(PendingOutlet.id.in_(pending_ids)))} \
        if pending_ids else {}
    for pid in pending_ids:
        if pid not in pend or pend[pid].group_id != g.id:
            raise AppError(422, "NOT_IN_CHAIN", "Every outlet must belong to this chain")
    if restaurant_ids:
        await db.execute(delete(OutletScope).where(OutletScope.restaurant_id.in_(restaurant_ids)))
        if sub:
            await db.flush()
            for rid in restaurant_ids:
                db.add(OutletScope(restaurant_id=rid, group_id=g.id, sub_owner_id=sub.id))
    for p in pend.values():
        p.sub_owner_id = sub.id if sub else None
    return [outlets[r].slug for r in restaurant_ids] + [p.slug for p in pend.values()], set(restaurant_ids)


async def add_sub_owner(db: AsyncSession, chain_id: UUID, data, actor_id: UUID | None) -> dict:
    g = await chain_service._chain(db, chain_id, lock=True)
    username = data.owner.username.lower()
    await _username_free_in_chain(db, g, username)
    user = chain_service._new_user(data.owner)
    db.add(user)
    await db.flush()
    sub = ChainSubOwner(group_id=g.id, user_id=user.id, username=username, region=data.region)
    db.add(sub)
    await db.flush()
    names, touched = await _apply(db, g, sub, data.restaurant_ids, data.pending_ids)
    await sync_owners(db, g, list(touched))
    _audit(db, g, actor_id, "sub_owner_added", {"name": user.name, "region": data.region, "outlets": names})
    await chain_service._commit(db)
    return await ownership(db, g.id)


async def update_sub_owner(db: AsyncSession, chain_id: UUID, sub_owner_id: UUID, data, actor_id) -> dict:
    g = await chain_service._chain(db, chain_id, lock=True)
    sub = await _sub_owner(db, g, sub_owner_id)
    changes = data.model_dump(exclude_unset=True)
    if "region" in changes:
        sub.region = changes["region"]
    if "restaurant_ids" in changes or "pending_ids" in changes:
        # the exact set: outlets left out return to the master owner, outlets taken from another sub-owner move
        before_r = set(await db.scalars(select(OutletScope.restaurant_id).where(OutletScope.sub_owner_id == sub.id)))
        before_p = set(await db.scalars(select(PendingOutlet.id).where(PendingOutlet.sub_owner_id == sub.id)))
        want_r = set(changes.get("restaurant_ids", before_r))
        want_p = set(changes.get("pending_ids", before_p))
        _, a = await _apply(db, g, sub, list(want_r - before_r), list(want_p - before_p))
        _, b = await _apply(db, g, None, list(before_r - want_r), list(before_p - want_p))
        await sync_owners(db, g, list(a | b))
    _audit(db, g, actor_id, "sub_owner_rescoped", {"sub_owner": str(sub.id), **{
        k: [str(x) for x in v] if isinstance(v, list) else v for k, v in changes.items()}})
    await chain_service._commit(db)
    return await ownership(db, g.id)


async def remove_sub_owner(db: AsyncSession, chain_id: UUID, sub_owner_id: UUID, actor_id: UUID | None) -> dict:
    """The sub-owner's outlets return to the master owner; their owner access ends. Their login is kept (it may
    hold other roles); the audit trail records the change."""
    g = await chain_service._chain(db, chain_id, lock=True)
    sub = await _sub_owner(db, g, sub_owner_id)
    outlets = list(await db.scalars(select(OutletScope.restaurant_id).where(OutletScope.sub_owner_id == sub.id)))
    user = await db.get(User, sub.user_id)
    await db.execute(delete(OutletScope).where(OutletScope.sub_owner_id == sub.id))
    await db.delete(sub)
    await sync_owners(db, g, outlets)
    _audit(db, g, actor_id, "sub_owner_removed", {"name": user.name if user else None, "outlets": len(outlets)})
    await chain_service._commit(db)
    return await ownership(db, g.id)


async def assign(db: AsyncSession, chain_id: UUID, assignments, actor_id: UUID | None) -> dict:
    """Matrix save: each outlet (live or pending) -> a sub-owner or None (master only). One transaction."""
    g = await chain_service._chain(db, chain_id, lock=True)
    subs = {s.id: s for s in await db.scalars(select(ChainSubOwner).where(ChainSubOwner.group_id == g.id))}
    by_target: dict[UUID | None, tuple[list, list]] = {}
    for a in assignments:
        if a.sub_owner_id is not None and a.sub_owner_id not in subs:
            raise not_found("Sub-owner")
        live, pend = by_target.setdefault(a.sub_owner_id, ([], []))
        (pend if a.pending else live).append(a.outlet_id)
    touched, changed = set(), []
    for target, (live, pend) in by_target.items():
        names, t = await _apply(db, g, subs.get(target) if target else None, live, pend)
        touched |= t
        changed += [f"{n} -> {subs[target].username if target else 'master'}" for n in names]
    await sync_owners(db, g, list(touched))
    _audit(db, g, actor_id, "outlets_reassigned", {"changes": changed[:50]})
    await chain_service._commit(db)
    return await ownership(db, g.id)


# ---------- hooks used by chain_service (creation, provisioning, re-link, merge) ----------

async def allocate_at_creation(db: AsyncSession, g: Group, sub_owners, live: dict, pending: dict, actor_id) -> None:
    """ChainCreate.sub_owners: each with outlet codes from the same request (live or pending)."""
    seen: set[str] = set()
    for so in sub_owners:
        username = so.owner.username.lower()
        if username == chain_service.MASTER_USERNAME:
            raise AppError(409, "USERNAME_RESERVED", "The username owner belongs to the chain's master owner; "
                                                     "give each sub-owner their own")
        if username in seen:
            raise AppError(409, "USERNAME_TAKEN", f"The username {username} is used twice in this chain")
        seen.add(username)
        user = chain_service._new_user(so.owner)
        db.add(user)
        await db.flush()
        sub = ChainSubOwner(group_id=g.id, user_id=user.id, username=username, region=so.region)
        db.add(sub)
        await db.flush()
        unknown = [s for s in so.outlet_slugs if s not in live and s not in pending]
        if unknown:
            raise AppError(422, "UNKNOWN_OUTLET", f"Outlet code {unknown[0]} is not one of this chain's outlets")
        await _apply(db, g, sub, [live[s] for s in so.outlet_slugs if s in live],
                     [pending[s] for s in so.outlet_slugs if s in pending])
        _audit(db, g, actor_id, "sub_owner_added", {"name": user.name, "region": so.region,
                                                    "outlets": list(so.outlet_slugs)})
    await sync_owners(db, g, list(live.values()))


async def on_provision(db: AsyncSession, g: Group, sub_owner_id: UUID | None, r: Restaurant) -> None:
    sub = await db.get(ChainSubOwner, sub_owner_id) if sub_owner_id else None
    if sub and sub.group_id == g.id:
        db.add(OutletScope(restaurant_id=r.id, group_id=g.id, sub_owner_id=sub_owner_id))
    await sync_owners(db, g, [r.id])


async def detach(db: AsyncSession, r: Restaurant) -> UUID | None:
    """Before an outlet leaves its group: drop its scope and return who owned it there (its sub-owner, else the
    source's owner of record), so that person can keep it as a sub-owner in the new chain."""
    row = (await db.execute(select(ChainSubOwner.user_id)
                            .join(OutletScope, OutletScope.sub_owner_id == ChainSubOwner.id)
                            .where(OutletScope.restaurant_id == r.id))).first()
    await db.execute(delete(OutletScope).where(OutletScope.restaurant_id == r.id))
    await db.flush()
    if row:
        return row[0]
    return (await db.get(Group, r.group_id)).owner_user_id


async def _sub_username(db: AsyncSession, g: Group, user_id: UUID, restaurant_id: UUID) -> str:
    """A sign-in name for a venue's previous owner turned sub-owner: their old username unless it is the master's
    `owner`, then one made from their name; never one already used in the chain."""
    current = await db.scalar(select(Membership.username).where(Membership.user_id == user_id,
                                                                Membership.restaurant_id == restaurant_id))
    if not current or current.startswith(chain_service.MASTER_USERNAME):  # `owner`, or `owner-old` once claimed
        name = (await db.get(User, user_id)).name
        current = re.sub(r"[^a-z0-9]+", ".", name.lower()).strip(".")[:28] or "subowner"
        current = "subowner" if current == chain_service.MASTER_USERNAME else current
    used = set(await db.scalars(
        select(Membership.username).join(Restaurant, Restaurant.id == Membership.restaurant_id)
        .where(Restaurant.group_id == g.id, Membership.user_id != user_id)))
    used |= set(await db.scalars(select(ChainSubOwner.username).where(ChainSubOwner.group_id == g.id)))
    name, n = current, 1
    while name in used:
        n += 1
        name = f"{current}{n}"[:30]
    return name


async def attach(db: AsyncSession, g: Group, r: Restaurant, previous_owner: UUID | None, region: str | None) -> None:
    """After an outlet joins chain g: its previous owner keeps it as a sub-owner (unless they are g's master)."""
    await db.flush()  # the outlet's new group_id must be stored before a same-chain scope can point at it
    if previous_owner and previous_owner != g.owner_user_id:
        sub = await db.scalar(select(ChainSubOwner).where(ChainSubOwner.group_id == g.id,
                                                          ChainSubOwner.user_id == previous_owner))
        if not sub:
            username = await _sub_username(db, g, previous_owner, r.id)
            sub = ChainSubOwner(group_id=g.id, user_id=previous_owner, username=username, region=region)
            db.add(sub)
            await db.flush()
        db.add(OutletScope(restaurant_id=r.id, group_id=g.id, sub_owner_id=sub.id))
    await sync_owners(db, g, [r.id])
