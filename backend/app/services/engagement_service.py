"""Customer engagement after a sale, and CRM data hygiene.

Module 3, review requests: after a completed sale (bill paid) the customer gets one WhatsApp message with the
restaurant's Google review link, asking for a review with a photo. Everyone gets the same message (no "only happy
customers" filtering and no reward for reviewing: both break Google's review policy). At most one request per
customer every `review_every_days`; never to a customer who withdrew WhatsApp consent.

Module 4, loyalty tiers: visits in a rolling window (`loyalty_window_days`). Elite tier = top 10 % of this
restaurant's customers by visits in the window (ties included) AND at least `elite_min_visits`; regular tier =
at least `regular_min_visits`; otherwise member. Re-evaluated at every sale. Moving up sends that tier's "advance"
reward; staying in a tier sends its "maintain" reward at most every `maintain_every_days`. Rewards are promotional,
so they only go to customers who opted in to WhatsApp offers.

Module 5, data hygiene: a sweep (every 1 / 7 / 30 days, plus "run now") flags customers with at most
`hygiene_max_visits` visits and none in the last `hygiene_window_months` months, and un-flags ones who came back.
"Purge" deletes the customer profile, their consent history and marketing / review / loyalty messages, and erases
their phone and name from bills and bill messages. Bills and their amounts stay (accounting records).

Every message is sent after the payment has committed, in its own transaction: nothing here can slow down or
undo a payment.
"""
import asyncio
import calendar
import logging
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.deps import Principal
from app.errors import not_found
from app.models import TIERS, Bill, ConsentEvent, CrmSettings, Customer, Restaurant, WhatsAppMessage
from app.services import audit_service, whatsapp_service
from app.utils.money import paise_to_rupees
from app.utils.time import now_utc

log = logging.getLogger("uvicorn.error")
RANK = {t: i for i, t in enumerate(TIERS)}
DEFAULT_REVIEW = ("Thank you for dining at {restaurant}, {name}! If you enjoyed your meal, please leave us a "
                  "Google review, and add a photo of your favourite dish: it really helps other diners find us.")
FIELDS = [c for c in CrmSettings.__table__.columns.keys()
          if c not in ("restaurant_id", "hygiene_last_sweep_at", "updated_at")]


# ---------- settings ----------

async def settings_for(db: AsyncSession, restaurant_id: UUID) -> CrmSettings:
    """Stored row, or an unsaved row with the defaults."""
    s = await db.get(CrmSettings, restaurant_id)
    if s:
        return s
    s = CrmSettings(restaurant_id=restaurant_id)
    for col in CrmSettings.__table__.columns:
        if col.default is not None and getattr(s, col.key) is None:
            setattr(s, col.key, col.default.arg if not callable(col.default.arg) else None)
    return s


def _fill(text: str, **values) -> str:
    for k, v in values.items():
        text = text.replace("{" + k + "}", v or "")
    return " ".join(text.replace(" ,", ",").split())


def review_text(s: CrmSettings, restaurant: str, name: str | None) -> str:
    body = _fill(s.review_message or DEFAULT_REVIEW, restaurant=restaurant, name=name or "")
    body = body.replace(", !", "!").replace(" !", "!")
    return f"{body}\n{s.review_url or 'https://g.page/r/…/review'}"


async def settings_out(p: Principal) -> dict:
    s = await settings_for(p.session, p.restaurant_id)
    out = {f: getattr(s, f) for f in FIELDS}
    nxt = s.hygiene_last_sweep_at + timedelta(days=s.hygiene_sweep_days) if s.hygiene_last_sweep_at else None
    return {**out, "hygiene_last_sweep_at": s.hygiene_last_sweep_at, "hygiene_next_sweep_at": nxt,
            "review_preview": review_text(s, p.restaurant.name, "Priya"),
            "whatsapp_configured": await whatsapp_service.credentials(p.session, p.restaurant_id) is not None}


async def update_settings(p: Principal, data) -> dict:
    db = p.session
    s = await db.get(CrmSettings, p.restaurant_id)
    if not s:
        s = CrmSettings(restaurant_id=p.restaurant_id)
        db.add(s)
    before = {f: getattr(s, f) for f in FIELDS}
    for f in FIELDS:
        setattr(s, f, getattr(data, f))
    changed = sorted(f for f in FIELDS if before[f] != getattr(s, f))
    if changed:
        audit_service.record(db, actor_id=p.user.id, action="crm.settings_updated", entity="crm_settings",
                             restaurant_id=p.restaurant_id, detail={"changed": changed})
    await db.commit()
    return await settings_out(p)


# ---------- after a sale: review request + loyalty ----------

async def _opted_out(db: AsyncSession, c: Customer) -> bool:
    last = await db.scalar(select(ConsentEvent.type).where(ConsentEvent.customer_id == c.id)
                           .order_by(ConsentEvent.created_at.desc()).limit(1))
    return last == "withdrawn"


async def _queue(db: AsyncSession, c: Customer, kind: str, text: str) -> WhatsAppMessage:
    msg = WhatsAppMessage(restaurant_id=c.restaurant_id, kind=kind, customer_id=c.id, phone=c.phone)
    db.add(msg)
    return msg


async def _send(db: AsyncSession, msg: WhatsAppMessage, text: str) -> None:
    payload = whatsapp_service.customer_text_payload(msg.phone, text, msg.kind)
    creds = await whatsapp_service.credentials(db, msg.restaurant_id)
    msg.status, msg.provider_message_id, msg.error = await whatsapp_service.send(payload, creds)
    msg.status_updated_at = now_utc()
    await db.commit()


def _window_visits(restaurant_id: UUID, since: datetime):
    return (select(Bill.customer_id, func.count().label("visits"))
            .where(Bill.restaurant_id == restaurant_id, Bill.voided.is_(False), Bill.customer_id.is_not(None),
                   Bill.created_at >= since)
            .group_by(Bill.customer_id).subquery())


async def _thresholds(db: AsyncSession, s: CrmSettings, since: datetime) -> tuple[int | None, int]:
    """(top-decile visit count, visits needed for the elite tier)."""
    v = _window_visits(s.restaurant_id, since)
    p90 = await db.scalar(select(func.percentile_disc(0.9).within_group(v.c.visits)))
    return p90, max(s.elite_min_visits, p90 or 0)


def tier_of(visits: int, elite_needs: int, s: CrmSettings) -> str:
    if visits >= elite_needs:
        return "elite"
    if visits >= s.regular_min_visits:
        return "regular"
    return "member"


async def _review(db: AsyncSession, s: CrmSettings, c: Customer, restaurant: str) -> None:
    now = now_utc()
    if not (s.review_enabled and s.review_url):
        return
    if c.review_requested_at and now - c.review_requested_at < timedelta(days=s.review_every_days):
        return
    if await _opted_out(db, c):
        return
    c.review_requested_at = now
    text = review_text(s, restaurant, c.name)
    msg = await _queue(db, c, "review", text)
    await db.commit()
    await _send(db, msg, text)


async def _loyalty(db: AsyncSession, s: CrmSettings, c: Customer, restaurant: str) -> None:
    now = now_utc()
    since = now - timedelta(days=s.loyalty_window_days)
    visits = await db.scalar(select(func.count()).select_from(Bill).where(
        Bill.customer_id == c.id, Bill.voided.is_(False), Bill.created_at >= since)) or 0
    _, elite_needs = await _thresholds(db, s, since)
    new, old = tier_of(visits, elite_needs, s), c.loyalty_tier
    if new != old:
        c.loyalty_tier, c.tier_changed_at = new, now
    text = None
    if new != "member" and s.loyalty_enabled and c.whatsapp_opt_in:
        if RANK[new] > RANK[old]:
            text = getattr(s, f"{new}_advance_message")
        elif new == old and (not c.loyalty_reward_at
                             or now - c.loyalty_reward_at >= timedelta(days=s.maintain_every_days)):
            text = getattr(s, f"{new}_maintain_message")
    if not text:
        await db.commit()
        return
    label = s.elite_label if new == "elite" else s.regular_label
    text = f"{restaurant}: {_fill(text, name=c.name or '', tier=label, restaurant=restaurant)}"
    c.loyalty_reward_at = now
    msg = await _queue(db, c, "loyalty", text)
    await db.commit()
    await _send(db, msg, text)


async def after_sale(bill_id: UUID) -> None:
    """Runs after the bill (and its WhatsApp copy) is done. Every failure is logged, never raised."""
    for step in (_review, _loyalty):
        try:
            async with SessionLocal() as db:
                bill = await db.scalar(select(Bill).where(Bill.id == bill_id))
                if not bill or bill.voided or not bill.customer_id:
                    return
                c = await db.scalar(select(Customer).where(Customer.id == bill.customer_id).with_for_update())
                if not c:
                    return
                s = await settings_for(db, bill.restaurant_id)
                restaurant = await db.scalar(select(Restaurant.name).where(Restaurant.id == bill.restaurant_id))
                await step(db, s, c, restaurant)
        except Exception:  # noqa: BLE001 - hard rule 10
            log.exception("%s failed for bill %s (payment is safe)", step.__name__, bill_id)


async def loyalty_overview(p: Principal) -> dict:
    db = p.session
    s = await settings_for(db, p.restaurant_id)
    since = now_utc() - timedelta(days=s.loyalty_window_days)
    p90, elite_needs = await _thresholds(db, s, since)
    v = _window_visits(p.restaurant_id, since)
    rows = (await db.execute(
        select(Customer, v.c.visits).join(v, v.c.customer_id == Customer.id)
        .where(Customer.restaurant_id == p.restaurant_id)
        .order_by(v.c.visits.desc(), Customer.last_visit.desc()).limit(500)
    )).all()
    customers = [{"id": c.id, "name": c.name, "phone": c.phone, "visits": n, "tier": tier_of(n, elite_needs, s),
                  "stored_tier": c.loyalty_tier, "whatsapp_opt_in": c.whatsapp_opt_in, "last_visit": c.last_visit}
                 for c, n in rows]
    counts = {t: 0 for t in TIERS}
    for c in customers:
        counts[c["tier"]] += 1
    sent = await db.scalar(select(func.count()).select_from(WhatsAppMessage).where(
        WhatsAppMessage.restaurant_id == p.restaurant_id, WhatsAppMessage.kind == "loyalty",
        WhatsAppMessage.created_at >= now_utc() - timedelta(days=30)))
    return {"window_days": s.loyalty_window_days, "top_decile_visits": p90, "elite_needs": elite_needs,
            "regular_needs": s.regular_min_visits, "counts": counts,
            "labels": {"elite": s.elite_label, "regular": s.regular_label, "member": "Member"},
            "customers": customers, "rewards_sent_30d": sent or 0}


# ---------- data hygiene ----------

def months_ago(now: datetime, n: int) -> datetime:
    y, m = now.year, now.month - n
    while m <= 0:
        m, y = m + 12, y - 1
    return now.replace(year=y, month=m, day=min(now.day, calendar.monthrange(y, m)[1]))


def _stale(restaurant_id: UUID, s: CrmSettings, now: datetime):
    cutoff = months_ago(now, s.hygiene_window_months)
    return and_(Customer.restaurant_id == restaurant_id, Customer.visit_count <= s.hygiene_max_visits,
                func.coalesce(Customer.last_visit, Customer.created_at) < cutoff)


async def sweep(db: AsyncSession, restaurant_id: UUID) -> dict:
    s = await settings_for(db, restaurant_id)
    if s not in db:
        db.add(s)
    now = now_utc()
    stale = _stale(restaurant_id, s, now)
    flagged = (await db.execute(update(Customer).where(stale, Customer.flagged_at.is_(None))
                                .values(flagged_at=now))).rowcount
    cleared = (await db.execute(update(Customer).where(Customer.restaurant_id == restaurant_id,
                                                       Customer.flagged_at.is_not(None), ~stale)
                                .values(flagged_at=None))).rowcount
    s.hygiene_last_sweep_at = now
    await db.commit()
    return {"flagged": flagged, "cleared": cleared}


async def run_sweep(p: Principal) -> dict:
    return await sweep(p.session, p.restaurant_id)


async def hygiene_overview(p: Principal) -> dict:
    s = await settings_for(p.session, p.restaurant_id)
    rows = await p.session.scalars(select(Customer).where(Customer.restaurant_id == p.restaurant_id,
                                                          Customer.flagged_at.is_not(None))
                                   .order_by(Customer.last_visit.asc().nulls_first()).limit(2000))
    last = s.hygiene_last_sweep_at
    return {"window_months": s.hygiene_window_months, "max_visits": s.hygiene_max_visits,
            "sweep_days": s.hygiene_sweep_days, "last_sweep_at": last,
            "next_sweep_at": last + timedelta(days=s.hygiene_sweep_days) if last else None,
            "flagged": [{"id": c.id, "name": c.name, "phone": c.phone, "visit_count": c.visit_count,
                         "first_visit": c.first_visit, "last_visit": c.last_visit,
                         "total_spend": paise_to_rupees(c.total_spend_paise), "whatsapp_opt_in": c.whatsapp_opt_in,
                         "flagged_at": c.flagged_at} for c in rows]}


async def purge(p: Principal, customer_ids: list[UUID], all_flagged: bool) -> dict:
    """Cascade erase: profile, consent history, marketing / review / loyalty messages; phone + name removed
    from bills and bill messages (the bills themselves stay: accounting records)."""
    db, rid = p.session, p.restaurant_id
    q = select(Customer).where(Customer.restaurant_id == rid)
    if all_flagged:
        q = q.where(Customer.flagged_at.is_not(None))
    else:
        q = q.where(Customer.id.in_(customer_ids))
    customers = list(await db.scalars(q.with_for_update()))
    if not all_flagged and len(customers) != len(set(customer_ids)):
        raise not_found("Customer")  # another restaurant's id, or already purged: never reveal which
    if not customers:
        return {"purged": 0}
    ids, phones = [c.id for c in customers], [c.phone for c in customers]
    mine = WhatsAppMessage.restaurant_id == rid
    await db.execute(delete(WhatsAppMessage).where(
        mine, WhatsAppMessage.kind.in_(("campaign", "review", "loyalty")),
        or_(WhatsAppMessage.customer_id.in_(ids), WhatsAppMessage.phone.in_(phones))))
    await db.execute(update(WhatsAppMessage).where(
        mine, WhatsAppMessage.kind == "bill",
        or_(WhatsAppMessage.customer_id.in_(ids), WhatsAppMessage.phone.in_(phones)))
        .values(phone="", customer_id=None))
    await db.execute(update(Bill).where(Bill.restaurant_id == rid, or_(Bill.customer_id.in_(ids),
                                                                         Bill.customer_phone.in_(phones)))
                     .values(customer_id=None, customer_phone=None, customer_name=None))
    await db.execute(delete(Customer).where(Customer.id.in_(ids)))  # consent_events cascade
    audit_service.record(db, actor_id=p.user.id, action="customer.purged", entity="customer",
                         restaurant_id=rid, detail={"count": len(ids), "bulk": all_flagged})
    await db.commit()
    return {"purged": len(ids)}


# ---------- scheduler (in-process, every 15 minutes) ----------

async def run_due_sweeps() -> int:
    """Sweep every active restaurant whose sweep is due. A Postgres advisory lock keeps two server processes
    from sweeping at the same time."""
    done = 0
    async with SessionLocal() as db:
        got = await db.scalar(select(func.pg_try_advisory_lock(0x5EED_C12A)))
        if not got:
            return 0
        try:
            now = now_utc()
            rows = (await db.execute(
                select(Restaurant.id, CrmSettings.hygiene_last_sweep_at, CrmSettings.hygiene_sweep_days)
                .outerjoin(CrmSettings, CrmSettings.restaurant_id == Restaurant.id)
                .where(Restaurant.active.is_(True))
            )).all()
            for rid, last, every in rows:
                if last is None or now - last >= timedelta(days=every or 7):
                    try:
                        await sweep(db, rid)
                        done += 1
                    except Exception:  # noqa: BLE001
                        await db.rollback()
                        log.exception("Data hygiene sweep failed for restaurant %s", rid)
        finally:
            await db.execute(select(func.pg_advisory_unlock(0x5EED_C12A)))
            await db.commit()
    return done


async def scheduler(interval_seconds: int = 900) -> None:
    from app.services import whatsapp_config_service

    while True:
        try:
            await run_due_sweeps()
        except Exception:  # noqa: BLE001
            log.exception("Data hygiene scheduler error")
        try:
            await whatsapp_config_service.recheck_due()  # WhatsApp key health (every WHATSAPP_RECHECK_HOURS)
        except Exception:  # noqa: BLE001
            log.exception("WhatsApp key re-check error")
        await asyncio.sleep(interval_seconds)
