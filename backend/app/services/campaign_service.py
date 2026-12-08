"""CRM cohorts (blueprint v3 §4A) and WhatsApp marketing campaigns (§4B).

Cohorts are computed from non-void bills in a period, per customer:
  one_time = exactly 1 visit, repeat = 2 .. (frequent_min - 1), frequent = frequent_min or more,
  lapsed = visited before the period but not in it. Revenue = what that cohort spent in the period.
Campaigns reach only customers who gave WhatsApp consent, never during quiet hours (21:00-09:00 IST),
and at most one marketing message per customer per 7 days (§10.3).
"""
import logging
from collections import defaultdict
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select

from app.db import SessionLocal
from app.deps import Principal
from app.errors import AppError, not_found
from app.models import Bill, Campaign, Customer, Restaurant, WhatsAppMessage
from app.services import whatsapp_service
from app.utils.money import paise_to_rupees
from app.utils.time import IST, ist_day_bounds, now_utc

log = logging.getLogger("uvicorn.error")
QUIET_START, QUIET_END = 21, 9
FREQUENCY_CAP = timedelta(days=7)
LABELS = {
    "one_time": "One-time visitors (exactly 1 visit)",
    "repeat": "Repeat customers",
    "frequent": "Frequent diners",
    "lapsed": "Lapsed (visited before, not in this period)",
}


def _now() -> datetime:
    """Patched in tests to check quiet hours."""
    return now_utc()


def cohort_of(visits: int, frequent_min: int) -> str:
    if visits >= frequent_min:
        return "frequent"
    return "one_time" if visits == 1 else "repeat"


async def compute(p: Principal, lo: datetime, hi: datetime, frequent_min: int) -> dict[str, list[dict]]:
    db, rid = p.session, p.restaurant_id
    rows = (await db.execute(
        select(Bill.customer_id, func.count(), func.sum(Bill.total_paise))
        .where(Bill.restaurant_id == rid, Bill.voided.is_(False), Bill.customer_id.is_not(None),
               Bill.created_at >= lo, Bill.created_at < hi)
        .group_by(Bill.customer_id)
    )).all()
    in_period = {cid: (int(n), int(total)) for cid, n, total in rows}
    before = set((await db.scalars(
        select(Bill.customer_id).distinct()
        .where(Bill.restaurant_id == rid, Bill.voided.is_(False), Bill.customer_id.is_not(None),
               Bill.created_at < lo)
    )).all())
    customers = {c.id: c for c in await db.scalars(select(Customer).where(Customer.restaurant_id == rid))}
    groups: dict[str, list[dict]] = defaultdict(list)
    for cid, c in customers.items():
        if cid in in_period:
            visits, spend = in_period[cid]
            key = cohort_of(visits, frequent_min)
        elif cid in before:
            visits, spend, key = 0, 0, "lapsed"
        else:
            continue
        groups[key].append({
            "customer_id": c.id, "phone": c.phone, "name": c.name, "visits": visits, "spend_paise": spend,
            "lifetime_visits": c.visit_count, "last_visit": c.last_visit, "whatsapp_opt_in": c.whatsapp_opt_in,
        })
    for members in groups.values():
        members.sort(key=lambda m: (-m["spend_paise"], -m["lifetime_visits"]))
    return groups


def _period(start: date | None, end: date | None) -> tuple[date, date]:
    today = now_utc().astimezone(IST).date()
    start, end = start or today.replace(day=1), end or today
    if end < start:
        start, end = end, start
    return start, end


async def cohorts(p: Principal, start: date | None, end: date | None, frequent_min: int | None,
                  members_limit: int = 50) -> dict:
    """Grouped summary for the CRM screen: never a raw list of transactions."""
    restaurant = await p.session.get(Restaurant, p.restaurant_id)
    fmin = frequent_min or restaurant.crm_frequent_min
    if fmin < 2:
        raise AppError(422, "INVALID_THRESHOLD", "Frequent must be 2 visits or more")
    start, end = _period(start, end)
    lo, hi = ist_day_bounds(start, end)
    groups = await compute(p, lo, hi, fmin)
    out = []
    for key in ("one_time", "repeat", "frequent", "lapsed"):
        members = groups.get(key, [])
        revenue = sum(m["spend_paise"] for m in members)
        label = LABELS[key]
        if key == "repeat":
            label = (f"Repeat customers (2-{fmin - 1} visits)" if fmin > 2
                     else "Repeat customers (none: frequent starts at 2)")
        if key == "frequent":
            label = f"Frequent diners ({fmin}+ visits)"
        out.append({
            "key": key, "label": label, "customers": len(members),
            "opted_in": sum(m["whatsapp_opt_in"] for m in members),
            "revenue": paise_to_rupees(revenue),
            "average_spend": paise_to_rupees(revenue // len(members)) if members else "0.00",
            "visits": sum(m["visits"] for m in members),
            "members": [{**{k: v for k, v in m.items() if k != "spend_paise"},
                         "spend": paise_to_rupees(m["spend_paise"])} for m in members[:members_limit]],
        })
    return {"start": start, "end": end, "frequent_min": fmin, "cohorts": out}


async def set_threshold(p: Principal, frequent_min: int) -> None:
    restaurant = await p.session.get(Restaurant, p.restaurant_id)
    restaurant.crm_frequent_min = frequent_min
    await p.session.commit()


# ---------- campaigns ----------

async def _audience(p: Principal, c: Campaign) -> tuple[list[dict], int]:
    """(reachable members, cohort size). Reachable = consented and not messaged in the last 7 days."""
    restaurant = await p.session.get(Restaurant, p.restaurant_id)
    groups = await compute(p, c.period_start, c.period_end, restaurant.crm_frequent_min)
    members = [m for g in groups.values() for m in g] if c.cohort == "all" else groups.get(c.cohort, [])
    recent = set((await p.session.scalars(
        select(WhatsAppMessage.phone).where(
            WhatsAppMessage.restaurant_id == p.restaurant_id, WhatsAppMessage.kind == "campaign",
            WhatsAppMessage.status.in_(("queued", "sent")),
            WhatsAppMessage.created_at >= _now() - FREQUENCY_CAP)
    )).all())
    return [m for m in members if m["whatsapp_opt_in"] and m["phone"] not in recent], len(members)


async def _campaign(p: Principal, campaign_id: UUID) -> Campaign:
    c = await p.session.scalar(select(Campaign).where(Campaign.id == campaign_id,
                                                      Campaign.restaurant_id == p.restaurant_id))
    if not c:
        raise not_found("Campaign")
    return c


async def campaign_out(p: Principal, c: Campaign) -> dict:
    counts = dict((await p.session.execute(
        select(WhatsAppMessage.status, func.count()).where(WhatsAppMessage.campaign_id == c.id)
        .group_by(WhatsAppMessage.status)
    )).all())
    out = {
        "id": c.id, "name": c.name, "cohort": c.cohort, "message": c.message, "media_url": c.media_url,
        "media_type": c.media_type, "status": c.status, "created_at": c.created_at, "sent_at": c.sent_at,
        "period_start": c.period_start.astimezone(IST).date(),
        "period_end": (c.period_end - timedelta(seconds=1)).astimezone(IST).date(),
        "results": {s: int(counts.get(s, 0)) for s in ("queued", "sent", "failed", "skipped")},
    }
    if c.status == "draft":
        reachable, size = await _audience(p, c)
        out["audience"] = {"cohort_size": size, "reachable": len(reachable),
                           "not_consented_or_recently_messaged": size - len(reachable)}
    return out


async def create_campaign(p: Principal, data) -> dict:
    if (data.media_url is None) != (data.media_type is None):
        raise AppError(422, "MEDIA", "Give both a media link and its type (image or document), or neither")
    start, end = _period(data.period_start, data.period_end)
    lo, hi = ist_day_bounds(start, end)
    c = Campaign(restaurant_id=p.restaurant_id, name=data.name, cohort=data.cohort, period_start=lo,
                 period_end=hi, message=data.message,
                 media_url=str(data.media_url) if data.media_url else None, media_type=data.media_type,
                 created_by=p.user.id)
    p.session.add(c)
    await p.session.commit()
    return await campaign_out(p, c)


async def list_campaigns(p: Principal) -> list[dict]:
    rows = await p.session.scalars(select(Campaign).where(Campaign.restaurant_id == p.restaurant_id)
                                   .order_by(Campaign.created_at.desc()).limit(100))
    return [await campaign_out(p, c) for c in rows]


async def get_campaign(p: Principal, campaign_id: UUID) -> dict:
    return await campaign_out(p, await _campaign(p, campaign_id))


async def start_campaign(p: Principal, campaign_id: UUID) -> tuple[dict, list[UUID]]:
    """Queues one message per reachable customer; the caller dispatches them after the response."""
    c = await _campaign(p, campaign_id)
    if c.status != "draft":
        raise AppError(409, "ALREADY_SENT", "This campaign was already sent")
    hour = _now().astimezone(IST).hour
    if hour >= QUIET_START or hour < QUIET_END:
        raise AppError(409, "QUIET_HOURS", "Marketing messages are not sent between 9 pm and 9 am")
    reachable, _ = await _audience(p, c)
    if not reachable:
        raise AppError(422, "NO_AUDIENCE", "Nobody in this cohort can be messaged (consent or 7-day limit)")
    msgs = [WhatsAppMessage(restaurant_id=p.restaurant_id, kind="campaign", campaign_id=c.id,
                            customer_id=m["customer_id"], phone=m["phone"]) for m in reachable]
    p.session.add_all(msgs)
    c.status, c.sent_at = "sending", _now()
    await p.session.commit()
    return await campaign_out(p, c), [m.id for m in msgs]


async def dispatch(campaign_id: UUID, message_ids: list[UUID]) -> None:
    """Background: send each queued message, store the outcome, then mark the campaign sent."""
    try:
        async with SessionLocal() as db:
            c = await db.get(Campaign, campaign_id)
            creds = await whatsapp_service.credentials(db, c.restaurant_id)
            for mid in message_ids:
                msg = await db.get(WhatsAppMessage, mid)
                if not msg or msg.status != "queued":
                    continue
                payload = whatsapp_service.campaign_payload(msg.phone, c.message, c.media_url, c.media_type)
                msg.status, msg.provider_message_id, msg.error = await whatsapp_service.send(payload, creds)
                await db.commit()
            c.status = "sent"
            await db.commit()
    except Exception:  # noqa: BLE001
        log.exception("Campaign %s dispatch failed", campaign_id)
