"""CRM (blueprint §10): customers are captured from bills by phone number.

Hard rule 10: a CRM failure must never delay or fail a payment. So the CRM update runs in its OWN
transaction after the bill has committed, and any error is logged and swallowed. `bills.crm_applied`
guarantees a bill is never counted twice.
"""
import logging
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.deps import Principal
from app.errors import not_found
from app.models import Bill, ConsentEvent, Customer
from app.utils.money import paise_to_rupees
from app.utils.time import now_utc

log = logging.getLogger("uvicorn.error")
CONSENT_WORDING = "Send me offers from this restaurant on WhatsApp. I can reply STOP any time."


def segment(visit_count: int, visits_30d: int, last_visit) -> str:
    """§10.2 default rules."""
    if last_visit and last_visit < now_utc() - timedelta(days=45):
        return "lapsed"
    if visits_30d >= 8:
        return "loyal"
    if visits_30d >= 4:
        return "frequent"
    if visit_count <= 1:
        return "new"
    return "occasional"


async def _apply(db: AsyncSession, bill_id: UUID, user_id: UUID | None, consent: bool) -> None:
    bill = await db.scalar(select(Bill).where(Bill.id == bill_id).with_for_update())
    if not bill or bill.crm_applied or bill.voided or not bill.customer_phone:
        return
    customer = await db.scalar(
        select(Customer)
        .where(Customer.restaurant_id == bill.restaurant_id, Customer.phone == bill.customer_phone)
        .with_for_update()
    )
    if not customer:
        customer = Customer(restaurant_id=bill.restaurant_id, phone=bill.customer_phone, first_visit=bill.created_at)
        db.add(customer)
        await db.flush()
    customer.visit_count += 1
    customer.total_spend_paise += bill.total_paise
    customer.last_visit = bill.created_at
    if bill.customer_name:
        customer.name = bill.customer_name
    if consent and not customer.whatsapp_opt_in:
        customer.whatsapp_opt_in = True
        db.add(ConsentEvent(restaurant_id=bill.restaurant_id, customer_id=customer.id, type="granted",
                            wording_shown=CONSENT_WORDING, recorded_by=user_id, bill_id=bill.id))
    bill.customer_id = customer.id
    bill.crm_applied = True
    await db.commit()


async def apply_bill_safely(bill_id: UUID, user_id: UUID | None, consent: bool) -> None:
    try:
        async with SessionLocal() as db:
            await _apply(db, bill_id, user_id, consent)
    except Exception:  # noqa: BLE001 - hard rule 10: never let CRM break a payment
        log.exception("CRM update failed for bill %s (payment is safe)", bill_id)


async def reverse_bill(db: AsyncSession, bill: Bill) -> None:
    """Inside the void transaction: take the visit and spend back off the customer."""
    if not bill.crm_applied or not bill.customer_id:
        return
    customer = await db.scalar(select(Customer).where(Customer.id == bill.customer_id).with_for_update())
    if customer:
        customer.visit_count = max(0, customer.visit_count - 1)
        customer.total_spend_paise = max(0, customer.total_spend_paise - bill.total_paise)
    bill.crm_applied = False


async def list_customers(p: Principal, search: str | None = None, seg: str | None = None) -> list[dict]:
    since = now_utc() - timedelta(days=30)
    visits = dict((await p.session.execute(
        select(Bill.customer_id, func.count())
        .where(Bill.restaurant_id == p.restaurant_id, Bill.voided.is_(False), Bill.customer_id.is_not(None),
               Bill.created_at >= since)
        .group_by(Bill.customer_id)
    )).all())
    stmt = select(Customer).where(Customer.restaurant_id == p.restaurant_id)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(Customer.phone.ilike(like) | Customer.name.ilike(like))
    rows = []
    for c in await p.session.scalars(stmt.order_by(Customer.last_visit.desc().nulls_last()).limit(1000)):
        v30 = visits.get(c.id, 0)
        out = {
            "id": c.id, "phone": c.phone, "name": c.name, "first_visit": c.first_visit, "last_visit": c.last_visit,
            "visit_count": c.visit_count, "visits_30d": v30, "total_spend": paise_to_rupees(c.total_spend_paise),
            "segment": segment(c.visit_count, v30, c.last_visit), "whatsapp_opt_in": c.whatsapp_opt_in,
        }
        if not seg or out["segment"] == seg:
            rows.append(out)
    return rows


async def set_consent(p: Principal, customer_id: UUID, opt_in: bool, wording: str) -> None:
    c = await p.session.scalar(
        select(Customer).where(Customer.id == customer_id, Customer.restaurant_id == p.restaurant_id)
    )
    if not c:
        raise not_found("Customer")
    if c.whatsapp_opt_in != opt_in:
        c.whatsapp_opt_in = opt_in
        p.session.add(ConsentEvent(restaurant_id=p.restaurant_id, customer_id=c.id,
                                   type="granted" if opt_in else "withdrawn", wording_shown=wording,
                                   recorded_by=p.user.id))
    await p.session.commit()
