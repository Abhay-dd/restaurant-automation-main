"""Guarded tenant purge (super admin): the one place data is ever hard-deleted.

Safeguards, in order (each refusal is a plain error):
  1. the tenant is force-stopped first (restaurant or its chain)                       409 NOT_STOPPED
  2. its bills were exported (ZIP of CSVs) within the last 24 hours                    409 EXPORT_REQUIRED
  3. the admin types the restaurant code (or the chain's exact name) to confirm        422 CONFIRM_MISMATCH
Then everything of the tenant goes in ONE transaction: orders, bills, stock ledger (the append-only trigger lets a
DELETE through only with SET LOCAL app.purge = 'on'), customers, staff logins that belong nowhere else, ... The
audit trail is kept (its restaurant / chain link is cleared) plus one "tenant.purged" row with name and code only.
"""
import csv
import io
import zipfile
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import AppError, not_found
from app.models import Bill, Group, Restaurant
from app.services import audit_service
from app.utils.money import paise_to_rupees
from app.utils.time import IST, now_utc

EXPORT_VALID_FOR = timedelta(hours=24)

# Every table holding tenant rows, children before parents (foreign keys decide the order).
TENANT_TABLES = (
    "outlet_scopes", "directive_recipients", "whatsapp_messages", "consent_events", "stock_movements",
    "order_items", "orders",
    "bill_lines", "bills", "recipe_lines", "dishes", "categories", "ingredients", "customers", "campaigns",
    "directives", "routing_rules", "expenses", "staff_shifts", "dining_tables", "crm_settings", "bill_counters",
    "media", "memberships",
)


# ---------- export ----------

def _money(paise: int | None) -> str:
    return paise_to_rupees(paise) if paise is not None else ""


async def _write_bills(db: AsyncSession, zf: zipfile.ZipFile, r: Restaurant, prefix: str = "") -> int:
    bills = (await db.scalars(select(Bill).where(Bill.restaurant_id == r.id)
                              .order_by(Bill.financial_year, Bill.number))).all()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["restaurant", "financial_year", "bill_number", "date_ist", "payment_mode", "subtotal", "discount",
                "tax", "gstin", "total", "customer_phone", "customer_name", "voided", "void_reason"])
    for b in bills:
        w.writerow([r.name, b.financial_year, b.number, b.created_at.astimezone(IST).strftime("%Y-%m-%d %H:%M"),
                    b.payment_mode, _money(b.subtotal_paise), _money(b.discount_paise), _money(b.tax_paise),
                    b.gstin or "", _money(b.total_paise), b.customer_phone or "", b.customer_name or "",
                    "yes" if b.voided else "no", b.void_reason or ""])
    zf.writestr(f"{prefix}bills.csv", out.getvalue())
    lines = io.StringIO()
    w = csv.writer(lines)
    w.writerow(["financial_year", "bill_number", "line", "item", "portion", "unit_price", "quantity", "line_total",
                "note"])
    for b in bills:
        for ln in sorted(b.lines, key=lambda x: x.position):
            w.writerow([b.financial_year, b.number, ln.position + 1, ln.name, ln.portion,
                        _money(ln.unit_price_paise), ln.quantity, _money(ln.line_total_paise), ln.note or ""])
    zf.writestr(f"{prefix}bill_lines.csv", lines.getvalue())
    return len(bills)


async def export_restaurant(db: AsyncSession, actor_id: UUID, restaurant_id: UUID) -> tuple[str, bytes]:
    r = await db.get(Restaurant, restaurant_id)
    if not r:
        raise not_found("Restaurant")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        n = await _write_bills(db, zf, r)
    r.last_export_at = now_utc()
    audit_service.record(db, actor_id=actor_id, action="tenant.exported", entity="restaurant", entity_id=r.id,
                         restaurant_id=r.id, group_id=r.group_id, detail={"bills": n})
    await db.commit()
    return f"{r.slug}-bills.zip", buf.getvalue()


async def export_chain(db: AsyncSession, actor_id: UUID, chain_id: UUID) -> tuple[str, bytes]:
    g = await db.get(Group, chain_id)
    if not g or g.kind != "chain":
        raise not_found("Chain")
    buf, total = io.BytesIO(), 0
    outlets = (await db.scalars(select(Restaurant).where(Restaurant.group_id == g.id).order_by(Restaurant.slug))).all()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for r in outlets:
            total += await _write_bills(db, zf, r, prefix=f"{r.slug}/")
            r.last_export_at = now_utc()
    audit_service.record(db, actor_id=actor_id, action="tenant.exported", entity="chain", entity_id=g.id,
                         group_id=g.id, detail={"bills": total, "outlets": len(outlets)})
    await db.commit()
    return f"chain-{str(g.id)[:8]}-bills.zip", buf.getvalue()


# ---------- purge ----------

def _exported(r: Restaurant) -> bool:
    return bool(r.last_export_at and now_utc() - r.last_export_at <= EXPORT_VALID_FOR)


async def _delete_restaurants(db: AsyncSession, ids: list[UUID]) -> set[UUID]:
    """Delete every row of these restaurants; returns the users who were members (cleaned up afterwards)."""
    members = set((await db.scalars(text("SELECT user_id FROM memberships WHERE restaurant_id = ANY(:ids)")
                                    .bindparams(ids=ids))).all())
    subs = set((await db.scalars(text("SELECT sub_owner_id FROM outlet_scopes WHERE restaurant_id = ANY(:ids)")
                                 .bindparams(ids=ids))).all())
    await db.execute(text("SET LOCAL app.purge = 'on'"))  # lets the stock ledger trigger allow this DELETE only
    for table in TENANT_TABLES:  # fixed names from the tuple above, never user input
        await db.execute(text(f"DELETE FROM {table} WHERE restaurant_id = ANY(:ids)").bindparams(ids=ids))
    await db.execute(text("UPDATE audit_log SET restaurant_id = NULL WHERE restaurant_id = ANY(:ids)")
                     .bindparams(ids=ids))
    await db.execute(text("DELETE FROM restaurants WHERE id = ANY(:ids)").bindparams(ids=ids))
    if subs:  # a sub-owner left without any outlet goes too (their login is then cleaned up like other staff)
        await db.execute(text("""DELETE FROM chain_sub_owners s WHERE s.id = ANY(:s)
                                 AND NOT EXISTS (SELECT 1 FROM outlet_scopes o WHERE o.sub_owner_id = s.id)""")
                         .bindparams(s=list(subs)))
    return members


async def _delete_group(db: AsyncSession, group_id: UUID) -> None:
    for sql in ("DELETE FROM whatsapp_configs WHERE group_id = :g", "DELETE FROM chain_versions WHERE group_id = :g",
                "DELETE FROM pending_outlets WHERE group_id = :g", "DELETE FROM chain_sub_owners WHERE group_id = :g",
                "UPDATE groups SET merged_into_id = NULL WHERE merged_into_id = :g",
                "UPDATE audit_log SET group_id = NULL WHERE group_id = :g",
                "DELETE FROM groups WHERE id = :g"):
        await db.execute(text(sql).bindparams(g=group_id))


async def _delete_orphan_users(db: AsyncSession, user_ids: set[UUID]) -> int:
    """Staff logins of the purged tenant that belong to nothing else (never the super admin or an owner of
    another chain / venue)."""
    if not user_ids:
        return 0
    gone = (await db.scalars(text("""
        DELETE FROM users u WHERE u.id = ANY(:ids) AND NOT u.is_super_admin
          AND NOT EXISTS (SELECT 1 FROM memberships m WHERE m.user_id = u.id)
          AND NOT EXISTS (SELECT 1 FROM groups g WHERE g.owner_user_id = u.id)
          AND NOT EXISTS (SELECT 1 FROM chain_sub_owners s WHERE s.user_id = u.id)
        RETURNING u.id""").bindparams(ids=list(user_ids)))).all()
    return len(gone)


async def _finish(db: AsyncSession, actor_id: UUID, entity: str, entity_id: UUID, detail: dict) -> dict:
    audit_service.record(db, actor_id=actor_id, action="tenant.purged", entity=entity, entity_id=entity_id,
                         detail=detail)
    await db.commit()
    return detail


async def purge_restaurant(db: AsyncSession, actor_id: UUID, restaurant_id: UUID, confirm: str) -> dict:
    """One restaurant: an outlet of a chain (the chain stays) or an independent venue (its group goes too)."""
    r = await db.scalar(select(Restaurant).where(Restaurant.id == restaurant_id).with_for_update(of=Restaurant))
    if not r:
        raise not_found("Restaurant")
    g = await db.get(Group, r.group_id)
    if r.active and g.active:
        raise AppError(409, "NOT_STOPPED", "Force-stop this restaurant first: only a stopped tenant can be deleted")
    if not _exported(r):
        raise AppError(409, "EXPORT_REQUIRED", "Download the bills export first (valid for 24 hours)")
    if confirm.strip() != r.slug:
        raise AppError(422, "CONFIRM_MISMATCH", f"Type the restaurant code {r.slug} exactly to confirm")
    bills = await db.scalar(select(func.count()).select_from(Bill).where(Bill.restaurant_id == r.id))
    detail = {"name": r.name, "code": r.slug, "kind": g.kind, "bills": bills}
    members = await _delete_restaurants(db, [r.id])
    if g.kind == "independent":
        await _delete_group(db, g.id)
    detail["logins_removed"] = await _delete_orphan_users(db, members | ({g.owner_user_id} - {None}))
    return await _finish(db, actor_id, "restaurant", r.id, detail)


async def purge_chain(db: AsyncSession, actor_id: UUID, chain_id: UUID, confirm: str) -> dict:
    """A whole chain: every outlet, pending outlets, version history, its WhatsApp key, the chain itself."""
    g = await db.scalar(select(Group).where(Group.id == chain_id).with_for_update(of=Group))
    if not g or g.kind != "chain":
        raise not_found("Chain")
    if g.active:
        raise AppError(409, "NOT_STOPPED", "Force-stop the chain first: only a stopped tenant can be deleted")
    outlets = (await db.scalars(select(Restaurant).where(Restaurant.group_id == g.id))).all()
    if any(not _exported(r) for r in outlets):
        raise AppError(409, "EXPORT_REQUIRED", "Download the chain's bills export first (valid for 24 hours)")
    if confirm.strip() != g.name:
        raise AppError(422, "CONFIRM_MISMATCH", f"Type the chain name {g.name} exactly to confirm")
    ids = [r.id for r in outlets]
    bills = await db.scalar(select(func.count()).select_from(Bill).where(Bill.restaurant_id.in_(ids))) if ids else 0
    detail = {"name": g.name, "kind": "chain", "outlets": [r.slug for r in outlets], "bills": bills}
    members = await _delete_restaurants(db, ids) if ids else set()
    owner = g.owner_user_id
    await _delete_group(db, g.id)
    detail["logins_removed"] = await _delete_orphan_users(db, members | ({owner} - {None}))
    return await _finish(db, actor_id, "chain", g.id, detail)

