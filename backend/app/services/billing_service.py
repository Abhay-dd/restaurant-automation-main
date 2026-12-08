"""Billing / POS sale finalization (blueprint §6.5).

ONE transaction: next bill number from the locked counter row (hard rule 5), bill + copied lines
(hard rule 3), stock deduction from recipes (§6.6 option A). After commit: CRM in its own transaction
(hard rule 10). A retry with the same idempotency key returns the original bill (hard rule 4).
"""
from collections import defaultdict
from datetime import date
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import SessionLocal
from app.deps import Principal
from app.errors import AppError, not_found
from app.models import Bill, BillCounter, BillLine, DiningTable, Dish, Order, Restaurant, Role, WhatsAppMessage
from app.schemas.billing import BillCreate
from app.services import (
    audit_service,
    crm_service,
    inventory_service,
    order_service,
    pdf_service,
    whatsapp_service,
)
from app.services.common import clean_phone
from app.utils.money import amount_to_paise, paise_to_rupees
from app.utils.time import financial_year, ist_day_bounds, now_utc, today_ist
from app.utils.urls import public_app_url

DISCOUNT_ROLES = {Role.manager.value, Role.owner.value}  # decision 4: cashier cannot discount
VOID_ROLES = DISCOUNT_ROLES


def public_urls(b: Bill) -> tuple[str, str]:
    base = settings.PUBLIC_API_URL.rstrip("/")
    page = f"{public_app_url()}/b/{b.public_token}"
    return page, f"{base}/api/v1/public/bills/{b.public_token}/pdf"


async def bill_out(db: AsyncSession, b: Bill, with_whatsapp: bool = True) -> dict:
    label = None
    if b.table_id:
        label = await db.scalar(select(DiningTable.label).where(DiningTable.id == b.table_id))
    wa = None
    if with_whatsapp and b.customer_phone:
        wa = await db.scalar(select(WhatsAppMessage).where(WhatsAppMessage.bill_id == b.id)
                             .order_by(WhatsAppMessage.created_at.desc()).limit(1))
    page, pdf = public_urls(b)
    return {
        "public_url": page, "pdf_url": pdf,
        "whatsapp_status": wa.status if wa else ("queued" if b.customer_phone else None),
        "whatsapp_error": wa.error if wa else None,
        "id": b.id, "number": b.number, "financial_year": b.financial_year,
        "bill_no": f"{b.financial_year}/{b.number}", "table_label": label,
        "subtotal": paise_to_rupees(b.subtotal_paise), "discount": paise_to_rupees(b.discount_paise),
        "tax": paise_to_rupees(b.tax_paise) if b.tax_paise is not None else None,
        "total": paise_to_rupees(b.total_paise), "total_paise": b.total_paise, "payment_mode": b.payment_mode,
        "customer_phone": b.customer_phone, "customer_name": b.customer_name, "voided": b.voided,
        "void_reason": b.void_reason, "created_at": b.created_at,
        "lines": [{"dish_id": li.dish_id, "name": li.name, "portion": li.portion,
                   "unit_price": paise_to_rupees(li.unit_price_paise),
                   "quantity": li.quantity, "line_total": paise_to_rupees(li.line_total_paise), "note": li.note}
                  for li in b.lines],
    }


async def _by_key(db: AsyncSession, restaurant_id: UUID, key: str) -> Bill | None:
    return await db.scalar(select(Bill).where(Bill.restaurant_id == restaurant_id, Bill.idempotency_key == key))


async def _next_number(db: AsyncSession, restaurant_id: UUID, fy: str) -> int:
    """Upsert + increment in one statement: the row stays locked until the bill commits, so two
    cashiers can never get the same number and a rolled-back bill leaves no gap."""
    stmt = (
        insert(BillCounter)
        .values(restaurant_id=restaurant_id, financial_year=fy, last_number=1)
        .on_conflict_do_update(
            index_elements=[BillCounter.restaurant_id, BillCounter.financial_year],
            set_={"last_number": BillCounter.last_number + 1},
        )
        .returning(BillCounter.last_number)
    )
    return (await db.execute(stmt)).scalar_one()


async def create_bill(p: Principal, data: BillCreate) -> tuple[dict, bool]:
    """Returns (bill, created). created=False means an idempotent replay of an earlier request."""
    db, rid = p.session, p.restaurant_id
    existing = await _by_key(db, rid, data.idempotency_key)
    if existing:
        return await bill_out(db, existing), False

    try:
        discount = amount_to_paise(data.discount, allow_zero=True)
    except ValueError as exc:
        raise AppError(422, "INVALID_AMOUNT", str(exc)) from None
    if discount and p.role not in DISCOUNT_ROLES:
        raise AppError(403, "FORBIDDEN", "Only a manager can give a discount")
    phone = clean_phone(data.customer_phone)

    if not data.order_ids and not data.items:
        raise AppError(422, "EMPTY_BILL", "Add orders or dishes to the bill")
    table_id = data.table_id
    if table_id:
        table = await db.scalar(select(DiningTable).where(DiningTable.id == table_id,
                                                          DiningTable.restaurant_id == rid))
        if not table:
            raise not_found("Table")

    # 1. Orders: lock them, check they are Ready/Served and unpaid. Prices were copied at order time.
    orders: list[Order] = []
    if data.order_ids:
        ids = set(data.order_ids)
        orders = list(await db.scalars(
            select(Order).where(Order.restaurant_id == rid, Order.id.in_(ids)).order_by(Order.created_at)
            .with_for_update()
        ))
        if len(orders) != len(ids):
            raise not_found("Order")
        if any(o.status == "paid" for o in orders):
            raise AppError(409, "ALREADY_PAID", "One of these orders is already paid")
        not_ready = [o for o in orders if o.status not in order_service.BILLABLE]
        if not_ready:
            raise AppError(409, "ORDER_NOT_READY", "Only Ready or Served orders can be billed")
        tables = {o.table_id for o in orders}
        if len(tables) > 1 or (table_id and tables != {table_id}):
            raise AppError(422, "MIXED_TABLES", "All orders on a bill must be from the same table")
        table_id = table_id or orders[0].table_id

    # One table session = one invoice: a table's bill must take its whole open tab, never part of it, and not
    # while dishes are still in the kitchen (else the rest would end up on a second invoice).
    if table_id:
        await order_service.lock_table(db, rid, table_id)
        tab = list(await db.scalars(select(Order).where(
            Order.restaurant_id == rid, Order.table_id == table_id, Order.status.in_(order_service.ACTIVE))))
        cooking = [o for o in tab if o.status not in order_service.BILLABLE]
        if cooking:
            raise AppError(409, "ORDERS_IN_KITCHEN",
                           f"{len(cooking)} order(s) on this table are still in the kitchen. Bill the table when "
                           "they are ready, or cancel them.")
        left_out = {o.id for o in tab} - {o.id for o in orders}
        if left_out:
            raise AppError(409, "TAB_INCOMPLETE",
                           "This table has more ready orders. Bill all of the table's orders together on one bill.")

    lines, sold, subtotal = [], defaultdict(int), 0
    for o in orders:
        for it in o.items:
            lines.append(BillLine(restaurant_id=rid, dish_id=it.dish_id, position=len(lines), name=it.name,
                                  portion=it.portion, unit_price_paise=it.unit_price_paise, quantity=it.quantity,
                                  line_total_paise=it.unit_price_paise * it.quantity, note=it.note))
            subtotal += it.unit_price_paise * it.quantity
            if it.dish_id:
                sold[(it.dish_id, it.portion)] += it.quantity

    # 2. Extra dishes billed directly at the counter (current prices).
    if data.items:
        dishes = {d.id: d for d in await db.scalars(select(Dish).where(
            Dish.restaurant_id == rid, Dish.id.in_({i.dish_id for i in data.items})))}
        if set(dishes) != {i.dish_id for i in data.items}:
            raise not_found("Dish")
        archived = [d.name for d in dishes.values() if d.archived]
        if archived:
            raise AppError(422, "DISH_UNAVAILABLE", f"Not on the menu any more: {', '.join(archived)}")
        for item in data.items:
            d = dishes[item.dish_id]
            price = order_service.portion_price(d, item.portion)
            if price is None:
                raise AppError(422, "PORTION_UNAVAILABLE", f"{d.name} is not sold as a {item.portion} portion")
            lines.append(BillLine(restaurant_id=rid, dish_id=d.id, position=len(lines), name=d.name,
                                  portion=item.portion, unit_price_paise=price, quantity=item.quantity,
                                  line_total_paise=price * item.quantity, note=item.note))
            subtotal += price * item.quantity
            sold[(d.id, item.portion)] += item.quantity
    if discount > subtotal:
        raise AppError(422, "DISCOUNT_TOO_LARGE", "Discount cannot be more than the bill")

    created_at = now_utc()
    fy = financial_year(created_at)
    try:
        number = await _next_number(db, rid, fy)
        bill = Bill(
            restaurant_id=rid, financial_year=fy, number=number, table_id=table_id,
            subtotal_paise=subtotal, discount_paise=discount, tax_paise=None, total_paise=subtotal - discount,
            payment_mode=data.payment_mode, customer_phone=phone, customer_name=data.customer_name,
            idempotency_key=data.idempotency_key, created_by=p.user.id, created_at=created_at,
        )
        db.add(bill)
        await db.flush()
        for line in lines:
            line.bill_id = bill.id
        db.add_all(lines)
        for o in orders:
            o.status, o.bill_id, o.paid_at = "paid", bill.id, created_at
        await inventory_service.deduct_for_sale(db, rid, bill.id, dict(sold), p.user.id)
        await db.commit()
    except IntegrityError:
        # Same idempotency key committed by a parallel retry: hand back that bill.
        await db.rollback()
        existing = await _by_key(db, rid, data.idempotency_key)
        if existing:
            return await bill_out(db, existing), False
        raise
    bill_id = bill.id

    if phone:
        await crm_service.apply_bill_safely(bill_id, p.user.id, data.whatsapp_consent)
    await db.refresh(bill)  # picks up customer_id written by the CRM transaction, and the lines
    return await bill_out(db, bill), True


async def _bill(p: Principal, bill_id: UUID, lock: bool = False) -> Bill:
    stmt = select(Bill).where(Bill.id == bill_id, Bill.restaurant_id == p.restaurant_id)
    if lock:
        stmt = stmt.with_for_update()
    bill = await p.session.scalar(stmt)
    if not bill:
        raise not_found("Bill")
    return bill


async def get_bill(p: Principal, bill_id: UUID) -> dict:
    return await bill_out(p.session, await _bill(p, bill_id))


async def list_bills(p: Principal, day: date | None = None, limit: int = 200) -> list[dict]:
    lo, hi = ist_day_bounds(day or today_ist(), day or today_ist())
    stmt = (
        select(Bill)
        .where(Bill.restaurant_id == p.restaurant_id, Bill.created_at >= lo, Bill.created_at < hi)
        .order_by(Bill.created_at.desc())
        .limit(limit)
    )
    return [await bill_out(p.session, b) for b in await p.session.scalars(stmt)]


async def void_bill(p: Principal, bill_id: UUID, reason: str) -> dict:
    """Manager/Owner only (decision 4). Reverses stock rows and the CRM visit (acceptance check 7)."""
    db = p.session
    bill = await _bill(p, bill_id, lock=True)
    if bill.voided:
        raise AppError(409, "ALREADY_VOIDED", "This bill is already void")
    bill.voided, bill.void_reason, bill.voided_at, bill.voided_by = True, reason, now_utc(), p.user.id
    await inventory_service.reverse_for_bill(db, p.restaurant_id, bill.id, p.user.id)
    await crm_service.reverse_bill(db, bill)
    audit_service.record(db, actor_id=p.user.id, action="bill.void", entity="bill", entity_id=bill.id,
                         restaurant_id=p.restaurant_id,
                         detail={"bill_no": f"{bill.financial_year}/{bill.number}", "reason": reason,
                                 "total": paise_to_rupees(bill.total_paise)})
    await db.commit()
    return await get_bill(p, bill_id)


async def shift_totals(p: Principal, day: date | None = None) -> dict:
    day = day or today_ist()
    lo, hi = ist_day_bounds(day, day)
    rows = (await p.session.execute(
        select(Bill.payment_mode, func.count(), func.coalesce(func.sum(Bill.total_paise), 0))
        .where(Bill.restaurant_id == p.restaurant_id, Bill.voided.is_(False),
               Bill.created_at >= lo, Bill.created_at < hi)
        .group_by(Bill.payment_mode)
    )).all()
    return {
        "date": day,
        "bills": sum(r[1] for r in rows),
        "total": paise_to_rupees(sum(int(r[2]) for r in rows)),
        "by_mode": {mode: paise_to_rupees(int(total)) for mode, _, total in rows},
    }


# ---------- WhatsApp bill (after commit: never delays or undoes a payment) ----------

async def send_bill_whatsapp(bill_id: UUID) -> dict:
    """Generates the bill link + PDF and sends it. Every outcome is stored; nothing is raised."""
    try:
        async with SessionLocal() as db:
            bill = await db.scalar(select(Bill).where(Bill.id == bill_id))
            if not bill or not bill.customer_phone:
                return {"status": "skipped", "error": "No customer phone on this bill"}
            restaurant = await db.get(Restaurant, bill.restaurant_id)
            msg = WhatsAppMessage(restaurant_id=bill.restaurant_id, kind="bill", bill_id=bill.id,
                                  customer_id=bill.customer_id, phone=bill.customer_phone)
            db.add(msg)
            await db.commit()
            _, pdf_url = public_urls(bill)
            payload = whatsapp_service.bill_payload(
                bill.customer_phone, pdf_url, f"bill-{bill.financial_year}-{bill.number}.pdf",
                f"{bill.financial_year}/{bill.number}", paise_to_rupees(bill.total_paise), restaurant.name,
            )
            creds = await whatsapp_service.credentials(db, bill.restaurant_id)
            msg.status, msg.provider_message_id, msg.error = await whatsapp_service.send(payload, creds)
            await db.commit()
            return {"status": msg.status, "error": msg.error}
    except Exception as exc:  # noqa: BLE001 - hard rule 10
        crm_service.log.exception("WhatsApp bill failed for %s (payment is safe)", bill_id)
        return {"status": "failed", "error": str(exc)[:300]}


async def resend_whatsapp(p: Principal, bill_id: UUID) -> dict:
    bill = await _bill(p, bill_id)
    if not bill.customer_phone:
        raise AppError(422, "NO_PHONE", "This bill has no customer phone number")
    return await send_bill_whatsapp(bill.id)


async def public_bill(db: AsyncSession, token: str) -> tuple[dict, str]:
    bill = await db.scalar(select(Bill).where(Bill.public_token == token))
    if not bill:
        raise AppError(404, "NOT_FOUND", "Bill not found")
    restaurant = await db.get(Restaurant, bill.restaurant_id)
    out = await bill_out(db, bill, with_whatsapp=False)
    out.pop("customer_phone", None)
    return out, restaurant.name


async def receipt_pdf(p: Principal, bill_id: UUID) -> tuple[bytes, str]:
    """POS print: the same fixed 80 mm receipt, for staff, by bill id (this restaurant only)."""
    bill = await bill_out(p.session, await _bill(p, bill_id), with_whatsapp=False)
    return _render(bill, p.restaurant.name)


def _render(bill: dict, restaurant_name: str) -> tuple[bytes, str]:
    lines = [{**li, "name": order_service.portion_label(li["name"], li["portion"])} for li in bill["lines"]]
    filename = f"bill-{bill['bill_no'].replace('/', '-')}.pdf"
    return pdf_service.bill_pdf(restaurant_name, {**bill, "lines": lines}), filename


async def public_bill_pdf(db: AsyncSession, token: str) -> tuple[bytes, str]:
    bill, restaurant_name = await public_bill(db, token)
    return _render(bill, restaurant_name)


async def whatsapp_feed(p: Principal, day: date | None = None) -> list[dict]:
    """Cashier view of automated bill messages for one IST day. Bill pipeline ONLY: campaign and staff-directive
    messages are excluded by kind, and every row is scoped to the caller's restaurant."""
    day = day or today_ist()
    lo, hi = ist_day_bounds(day, day)
    rows = (await p.session.execute(
        select(WhatsAppMessage, Bill)
        .join(Bill, Bill.id == WhatsAppMessage.bill_id)
        .where(WhatsAppMessage.restaurant_id == p.restaurant_id, WhatsAppMessage.kind == "bill",
               Bill.restaurant_id == p.restaurant_id, WhatsAppMessage.created_at >= lo, WhatsAppMessage.created_at < hi)
        .order_by(WhatsAppMessage.created_at.desc()).limit(200)
    )).all()
    return [{
        "message_id": m.id, "bill_id": b.id, "bill_no": f"{b.financial_year}/{b.number}",
        "total": paise_to_rupees(b.total_paise), "phone": m.phone, "status": m.status, "error": m.error,
        "sent_at": m.created_at, "status_updated_at": m.status_updated_at,
    } for m, b in rows]
