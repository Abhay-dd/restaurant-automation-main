"""Orders (blueprint v3 §3A, §3B): guest QR and waiter orders with portions and notes, kitchen statuses
pending -> cooking -> ready -> served (-> paid through billing), cancel with a reason.

Every status change is ONE atomic UPDATE ... WHERE status IN (allowed), so two taps never create two results.
Every query is scoped to the restaurant (principal.restaurant_id, or the restaurant resolved from the QR).
"""
import time
from collections import defaultdict, deque
from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.deps import Principal
from app.errors import AppError, not_found
from app.models import DiningTable, Dish, Order, OrderItem, Role
from app.services import public_service
from app.utils.money import paise_to_rupees
from app.utils.time import now_utc

ACTIVE = ("pending", "cooking", "ready", "served")
KITCHEN_VIEW = ("pending", "cooking", "ready")
BILLABLE = ("ready", "served")
PORTION_LABEL = {"full": "Full", "half": "Half", "quarter": "Quarter"}

# target status -> (allowed current statuses, roles allowed, timestamp column)
TRANSITIONS = {
    "cooking": (("pending",), {Role.kitchen.value, Role.manager.value}, "cooking_at"),
    "ready": (("cooking",), {Role.kitchen.value, Role.manager.value}, "ready_at"),
    "served": (("ready",), {Role.waiter.value, Role.manager.value}, "served_at"),
    "cancelled": (("pending", "cooking"), {Role.waiter.value, Role.manager.value}, None),
}


# ---------- guest rate limit: per table token, not per IP (hard rule 11) ----------

_guest_hits: dict[str, deque] = defaultdict(deque)


def _rate_limit(table_token: str) -> None:
    now, window = time.monotonic(), settings.GUEST_ORDER_WINDOW_SECONDS
    hits = _guest_hits[table_token]
    while hits and now - hits[0] > window:
        hits.popleft()
    if len(hits) >= settings.GUEST_ORDER_LIMIT:
        raise AppError(429, "TOO_MANY_ORDERS", "Too many orders from this table. Please ask the staff.")
    hits.append(now)


# ---------- building items: the server sets every price (hard rule 2) ----------

def portion_price(dish: Dish, portion: str) -> int | None:
    return {"full": dish.price_paise, "half": dish.price_half_paise, "quarter": dish.price_quarter_paise}[portion]


async def build_items(db: AsyncSession, restaurant_id: UUID, items) -> list[OrderItem]:
    ids = {i.dish_id for i in items}
    dishes = {d.id: d for d in await db.scalars(
        select(Dish).where(Dish.restaurant_id == restaurant_id, Dish.id.in_(ids))
    )}
    if set(dishes) != ids:
        raise not_found("Dish")
    out = []
    for pos, item in enumerate(items):
        d = dishes[item.dish_id]
        if d.archived or not d.available:
            raise AppError(422, "DISH_SOLD_OUT", f"{d.name} is not available right now")
        price = portion_price(d, item.portion)
        if price is None:
            raise AppError(422, "PORTION_UNAVAILABLE", f"{d.name} is not sold as a {item.portion} portion")
        if item.portion in (d.sold_out_portions or []):
            raise AppError(422, "DISH_SOLD_OUT", f"{PORTION_LABEL[item.portion]} {d.name} is out of stock right now")
        out.append(OrderItem(restaurant_id=restaurant_id, dish_id=d.id, position=pos, name=d.name,
                             portion=item.portion, unit_price_paise=price, quantity=item.quantity,
                             note=item.note or None))
    return out


def order_out(o: Order, table_label: str, with_prices: bool = True) -> dict:
    now = now_utc()
    out = {
        "id": o.id, "table_id": o.table_id, "table_label": table_label, "source": o.source, "status": o.status,
        "order_note": o.order_note, "waiter_id": o.waiter_id, "created_at": o.created_at, "ready_at": o.ready_at,
        "minutes_waiting": int((now - o.created_at).total_seconds() // 60),
        "items": [{"dish_id": i.dish_id, "name": i.name, "portion": i.portion, "quantity": i.quantity, "note": i.note,
                   **({"unit_price": paise_to_rupees(i.unit_price_paise),
                       "line_total": paise_to_rupees(i.unit_price_paise * i.quantity)} if with_prices else {})}
                  for i in o.items],
    }
    if with_prices:
        out["total"] = paise_to_rupees(sum(i.unit_price_paise * i.quantity for i in o.items))
    return out


async def _labels(db: AsyncSession, restaurant_id: UUID) -> dict[UUID, str]:
    return dict((await db.execute(
        select(DiningTable.id, DiningTable.label).where(DiningTable.restaurant_id == restaurant_id)
    )).all())


async def lock_table(db: AsyncSession, restaurant_id: UUID, table_id: UUID) -> None:
    """Serialise everything that changes a table's tab (new orders, the bill) on the table row, so an order
    placed while the bill is being paid either lands on that bill's tab first or starts the next one."""
    await db.execute(select(DiningTable.id)
                     .where(DiningTable.id == table_id, DiningTable.restaurant_id == restaurant_id)
                     .with_for_update())


async def _save(db: AsyncSession, order: Order, items: list[OrderItem], restaurant_id: UUID, key: str) -> Order:
    await lock_table(db, restaurant_id, order.table_id)
    db.add(order)
    try:
        await db.flush()
        for it in items:
            it.order_id = order.id
        db.add_all(items)
        await db.commit()
    except IntegrityError:  # same idempotency key raced in: return the stored order
        await db.rollback()
        existing = await _by_key(db, restaurant_id, key)
        if existing:
            return existing
        raise
    await db.refresh(order)
    return order


async def _by_key(db: AsyncSession, restaurant_id: UUID, key: str) -> Order | None:
    return await db.scalar(select(Order).where(Order.restaurant_id == restaurant_id, Order.idempotency_key == key))


# ---------- staff orders (waiter app) ----------

async def create_staff_order(p: Principal, data) -> tuple[dict, bool]:
    db, rid = p.session, p.restaurant_id
    existing = await _by_key(db, rid, data.idempotency_key)
    if existing:
        return order_out(existing, (await _labels(db, rid)).get(existing.table_id, "")), False
    table = await db.scalar(select(DiningTable).where(DiningTable.id == data.table_id,
                                                      DiningTable.restaurant_id == rid))
    if not table:
        raise not_found("Table")
    items = await build_items(db, rid, data.items)
    order = Order(restaurant_id=rid, table_id=table.id, source="waiter", order_note=data.order_note or None,
                  waiter_id=p.user.id if p.role == Role.waiter.value else None,
                  idempotency_key=data.idempotency_key)
    order = await _save(db, order, items, rid, data.idempotency_key)
    return order_out(order, table.label), True


# ---------- guest orders (QR, no login) ----------

async def create_guest_order(db: AsyncSession, slug: str, token: str, data) -> tuple[dict, bool]:
    restaurant, table = await public_service.resolve_table(db, slug, token)  # 404 / 403 SERVICE_PAUSED
    existing = await _by_key(db, restaurant.id, data.idempotency_key)
    if existing:
        if existing.table_id != table.id:
            raise AppError(409, "CONFLICT", "This order key was already used")
        return guest_out(existing, table.label), False
    _rate_limit(token)
    items = await build_items(db, restaurant.id, data.items)
    order = Order(restaurant_id=restaurant.id, table_id=table.id, source="guest", order_note=data.order_note or None,
                  idempotency_key=data.idempotency_key)
    order = await _save(db, order, items, restaurant.id, data.idempotency_key)
    return guest_out(order, table.label), True


def guest_out(o: Order, table_label: str) -> dict:
    return {**order_out(o, table_label), "tracking_token": o.public_token, "waiter_id": None}


async def _guest_order(db: AsyncSession, tracking_token: str) -> Order:
    order = await db.scalar(select(Order).where(Order.public_token == tracking_token))
    if not order:
        raise AppError(404, "NOT_FOUND", "Order not found")
    return order


async def guest_track(db: AsyncSession, tracking_token: str) -> dict:
    order = await _guest_order(db, tracking_token)
    label = await db.scalar(select(DiningTable.label).where(DiningTable.id == order.table_id))
    return guest_out(order, label)


async def guest_cancel(db: AsyncSession, tracking_token: str) -> dict:
    """Guests may cancel only while the kitchen has not started (blueprint §6.1)."""
    order = await _guest_order(db, tracking_token)
    result = await db.execute(
        update(Order).where(Order.id == order.id, Order.status == "pending")
        .values(status="cancelled", cancel_reason="cancelled by guest").returning(Order.id)
    )
    if not result.first():
        await db.rollback()
        raise AppError(409, "CANNOT_CANCEL", "The kitchen has already started this order")
    await db.commit()
    await db.refresh(order)
    return await guest_track(db, tracking_token)


# ---------- kitchen, waiter, cashier views ----------

async def list_active(p: Principal, table_id: UUID | None = None) -> list[dict]:
    """Kitchen sees pending/cooking/ready WITHOUT prices (§7.3); others see active orders with prices."""
    kitchen = p.role == Role.kitchen.value
    stmt = select(Order).where(Order.restaurant_id == p.restaurant_id,
                               Order.status.in_(KITCHEN_VIEW if kitchen else ACTIVE))
    if table_id:
        stmt = stmt.where(Order.table_id == table_id)
    labels = await _labels(p.session, p.restaurant_id)
    rows = await p.session.scalars(stmt.order_by(Order.created_at))
    return [order_out(o, labels.get(o.table_id, ""), with_prices=not kitchen) for o in rows]


async def set_status(p: Principal, order_id: UUID, target: str, reason: str | None) -> dict:
    if target not in TRANSITIONS:
        raise AppError(422, "INVALID_STATUS", "Status must be cooking, ready, served or cancelled")
    allowed_from, roles, stamp = TRANSITIONS[target]
    if p.role not in roles:
        raise AppError(403, "FORBIDDEN", "Your role cannot set this status")
    if target == "cancelled" and not (reason and reason.strip()):
        raise AppError(422, "REASON_REQUIRED", "Give a reason to cancel")
    values = {"status": target}
    if stamp:
        values[stamp] = now_utc()
    if target == "cancelled":
        values["cancel_reason"] = reason.strip()
    result = await p.session.execute(
        update(Order)
        .where(Order.id == order_id, Order.restaurant_id == p.restaurant_id, Order.status.in_(allowed_from))
        .values(**values)
        .returning(Order.id)
    )
    if not result.first():
        await p.session.rollback()
        current = await p.session.scalar(select(Order.status).where(
            Order.id == order_id, Order.restaurant_id == p.restaurant_id))
        if current is None:
            raise not_found("Order")
        raise AppError(409, "INVALID_TRANSITION", f"Order is {current}; it cannot become {target}")
    await p.session.commit()
    order = await p.session.scalar(select(Order).where(Order.id == order_id))
    await p.session.refresh(order)
    label = (await _labels(p.session, p.restaurant_id)).get(order.table_id, "")
    return order_out(order, label, with_prices=p.role != Role.kitchen.value)


async def ready_feed(p: Principal, since: datetime | None) -> dict:
    """Waiter notification (§3B.2): orders that became Ready since `since` for this waiter's tables, or
    guest orders (no owner) for every waiter. The app polls this and shows a banner with a sound."""
    stmt = select(Order).where(Order.restaurant_id == p.restaurant_id, Order.status == "ready")
    if since:
        stmt = stmt.where(Order.ready_at > since)
    if p.role == Role.waiter.value:
        stmt = stmt.where(or_(Order.waiter_id == p.user.id, Order.waiter_id.is_(None)))
    labels = await _labels(p.session, p.restaurant_id)
    rows = await p.session.scalars(stmt.order_by(Order.ready_at))
    return {"now": now_utc(), "ready": [order_out(o, labels.get(o.table_id, ""), with_prices=False) for o in rows]}


async def open_for_table(p: Principal, table_id: UUID) -> dict:
    """Cashier POS: tap a table and the bill is pre-filled from its unpaid orders (§3B.3)."""
    table = await p.session.scalar(select(DiningTable).where(DiningTable.id == table_id,
                                                             DiningTable.restaurant_id == p.restaurant_id))
    if not table:
        raise not_found("Table")
    orders = list(await p.session.scalars(
        select(Order).where(Order.restaurant_id == p.restaurant_id, Order.table_id == table_id,
                            Order.status.in_(ACTIVE)).order_by(Order.created_at)
    ))
    billable = [o for o in orders if o.status in BILLABLE]
    total = sum(i.unit_price_paise * i.quantity for o in billable for i in o.items)
    return {
        "table_id": table.id, "table_label": table.label,
        "orders": [{**order_out(o, table.label), "billable": o.status in BILLABLE} for o in orders],
        "billable_total": paise_to_rupees(total),
    }


async def open_tables(p: Principal) -> list[dict]:
    """POS table list: every table with unpaid orders and its running total."""
    orders = await p.session.scalars(select(Order).where(Order.restaurant_id == p.restaurant_id,
                                                         Order.status.in_(ACTIVE)))
    agg: dict[UUID, dict] = {}
    for o in orders:
        a = agg.setdefault(o.table_id, {"orders": 0, "billable": 0, "total": 0})
        a["orders"] += 1
        a["billable"] += o.status in BILLABLE
        a["total"] += sum(i.unit_price_paise * i.quantity for i in o.items)
    labels = await _labels(p.session, p.restaurant_id)
    rows = sorted(agg.items(), key=lambda kv: labels.get(kv[0], ""))
    return [{"table_id": t, "table_label": labels.get(t, ""), "orders": a["orders"], "billable_orders": a["billable"],
             "total": paise_to_rupees(a["total"])} for t, a in rows]


def portion_label(name: str, portion: str) -> str:
    return name if portion == "full" else f"{name} ({PORTION_LABEL[portion]})"
