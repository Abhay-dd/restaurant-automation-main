"""Financial and overhead dashboard (blueprint §11) and the Manager operational hub (§7.5).

Net operating profit = gross revenue - COGS - operational overhead (salary, rent, other)
                       - utility bills (electricity, water).
COGS uses the cost snapshot stored on each sale stock row, for bills that are not void.
"""
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select

from app.deps import Principal
from app.models import (
    UTILITY_CATEGORIES,
    Bill,
    BillLine,
    ChainSubOwner,
    Expense,
    Ingredient,
    Membership,
    Order,
    OutletScope,
    PendingOutlet,
    Restaurant,
    Role,
    StockMovement,
    User,
)
from app.services import crm_service, inventory_service
from app.utils.money import paise_to_rupees
from app.utils.time import IST, ist_day_bounds, today_ist

MAX_RANGE_DAYS = 400


def _r(paise: int) -> str:
    return paise_to_rupees(paise)


async def summary(p: Principal, start: date, end: date) -> dict:
    if end < start:
        start, end = end, start
    if (end - start).days > MAX_RANGE_DAYS:
        start = end - timedelta(days=MAX_RANGE_DAYS)
    db, rid = p.session, p.restaurant_id
    lo, hi = ist_day_bounds(start, end)
    live = (Bill.restaurant_id == rid, Bill.voided.is_(False), Bill.created_at >= lo, Bill.created_at < hi)

    bills = (await db.execute(select(Bill.created_at, Bill.total_paise).where(*live))).all()
    revenue = sum(t for _, t in bills)
    daily = defaultdict(lambda: {"revenue": 0, "bills": 0})
    for created, total in bills:
        day = created.astimezone(IST).date()
        daily[day]["revenue"] += total
        daily[day]["bills"] += 1

    cogs_rows = (await db.execute(
        select(StockMovement.change_qty, StockMovement.unit_cost_paise)
        .join(Bill, Bill.id == StockMovement.ref_bill_id)
        .where(StockMovement.restaurant_id == rid, StockMovement.reason == "sale", *live)
    )).all()
    cogs_exact = sum((-q * c for q, c in cogs_rows if c is not None), Decimal(0))
    cogs = int(cogs_exact.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    cogs_incomplete = any(c is None for _, c in cogs_rows)

    expenses = (await db.execute(
        select(Expense.category, Expense.salary_role, func.sum(Expense.amount_paise))
        .where(Expense.restaurant_id == rid, Expense.expense_date >= start, Expense.expense_date <= end)
        .group_by(Expense.category, Expense.salary_role)
    )).all()
    by_category: dict[str, int] = defaultdict(int)
    salary_by_role: dict[str, int] = defaultdict(int)
    for category, role, total in expenses:
        by_category[category] += int(total)
        if category == "salary":
            salary_by_role[role] += int(total)
    utilities = sum(v for k, v in by_category.items() if k in UTILITY_CATEGORIES)
    overhead = sum(v for k, v in by_category.items() if k not in UTILITY_CATEGORIES)

    top = (await db.execute(
        select(BillLine.name, func.sum(BillLine.quantity).label("qty"), func.sum(BillLine.line_total_paise))
        .join(Bill, Bill.id == BillLine.bill_id)
        .where(*live)
        .group_by(BillLine.name)
        .order_by(func.sum(BillLine.quantity).desc())
        .limit(10)
    )).all()

    gross_profit = revenue - cogs
    return {
        "from": start, "to": end,
        "gross_revenue": _r(revenue), "bills": len(bills),
        "average_bill": _r(revenue // len(bills)) if bills else "0.00",
        "cogs": _r(cogs), "cogs_incomplete": cogs_incomplete,
        "gross_profit": _r(gross_profit),
        "overhead": _r(overhead), "utilities": _r(utilities),
        "expenses_by_category": {k: _r(v) for k, v in sorted(by_category.items())},
        "salary_by_role": {k: _r(v) for k, v in sorted(salary_by_role.items())},
        "net_profit": _r(gross_profit - overhead - utilities),
        "net_profit_paise": gross_profit - overhead - utilities,
        "totals_paise": {"revenue": revenue, "cogs": cogs, "overhead": overhead, "utilities": utilities,
                         "net_profit": gross_profit - overhead - utilities},
        "top_dishes": [{"name": n, "quantity": int(q), "revenue": _r(int(t))} for n, q, t in top],
        "daily": [{"date": d, "revenue": _r(v["revenue"]), "bills": v["bills"]} for d, v in sorted(daily.items())],
    }


async def hub(p: Principal) -> dict:
    """Manager operational hub: staff presence, stock alerts, overhead, sales and CRM in one call."""
    db, rid = p.session, p.restaurant_id
    today = today_ist()
    online = (await db.scalars(
        select(Membership).where(Membership.restaurant_id == rid, Membership.active.is_(True),
                                 Membership.on_duty.is_(True))
    )).all()
    staff_total = await db.scalar(select(func.count()).select_from(Membership).where(
        Membership.restaurant_id == rid, Membership.active.is_(True)))
    low = (await db.scalars(
        select(Ingredient).where(Ingredient.restaurant_id == rid, Ingredient.archived.is_(False),
                                 Ingredient.stock_cached <= Ingredient.reorder_level)
        .order_by(Ingredient.stock_cached).limit(20)
    )).all()
    customers = await crm_service.list_customers(p)
    order_counts = dict((await db.execute(
        select(Order.status, func.count()).where(Order.restaurant_id == rid,
                                                 Order.status.in_(("pending", "cooking", "ready", "served")))
        .group_by(Order.status)
    )).all())
    return {
        "orders": {s: int(order_counts.get(s, 0)) for s in ("pending", "cooking", "ready", "served")},
        "staff_online": [{"user_id": m.user_id, "name": m.user.name, "role": m.role.value,
                          "since": m.on_duty_changed_at} for m in online],
        "staff_active": staff_total,
        "low_stock": [inventory_service.ingredient_out(i) for i in low],
        "today": await summary(p, today, today),
        "month": await summary(p, today.replace(day=1), today),
        "customers": {
            "total": len(customers),
            "opted_in": sum(1 for c in customers if c["whatsapp_opt_in"]),
            "recent": customers[:5],
        },
    }


FIGURES = ("revenue", "cogs", "overhead", "utilities", "net_profit")


def _zero() -> dict:
    return {"bills": 0, "footfall": 0, "cogs_incomplete": False, **dict.fromkeys(FIGURES, 0)}


async def figures(db, restaurant_ids: list, start: date, end: date) -> dict:
    """Revenue, COGS, overhead, utilities, net and footfall for MANY restaurants in one pass (three grouped
    queries, not one summary per outlet). Same rules as summary(). Every id gets a row: an outlet with no
    activity is an explicit zero baseline, never missing and never null. Footfall = visits = paid bills
    (party size is not recorded)."""
    out = {rid: _zero() for rid in restaurant_ids}
    if not restaurant_ids:
        return out
    lo, hi = ist_day_bounds(start, end)
    live = (Bill.restaurant_id.in_(restaurant_ids), Bill.voided.is_(False), Bill.created_at >= lo,
            Bill.created_at < hi)
    for rid, n, total in (await db.execute(
        select(Bill.restaurant_id, func.count(), func.coalesce(func.sum(Bill.total_paise), 0))
        .where(*live).group_by(Bill.restaurant_id)
    )).all():
        out[rid].update(bills=int(n), footfall=int(n), revenue=int(total))
    for rid, exact, missing in (await db.execute(
        select(StockMovement.restaurant_id,
               func.coalesce(func.sum(-StockMovement.change_qty * StockMovement.unit_cost_paise), 0),
               func.bool_or(StockMovement.unit_cost_paise.is_(None)))
        .join(Bill, Bill.id == StockMovement.ref_bill_id)
        .where(StockMovement.reason == "sale", *live)
        .group_by(StockMovement.restaurant_id)
    )).all():
        out[rid]["cogs"] = int(Decimal(exact).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        out[rid]["cogs_incomplete"] = bool(missing)
    for rid, category, total in (await db.execute(
        select(Expense.restaurant_id, Expense.category, func.sum(Expense.amount_paise))
        .where(Expense.restaurant_id.in_(restaurant_ids), Expense.expense_date >= start, Expense.expense_date <= end)
        .group_by(Expense.restaurant_id, Expense.category)
    )).all():
        out[rid]["utilities" if category in UTILITY_CATEGORIES else "overhead"] += int(total)
    for f in out.values():
        f["net_profit"] = f["revenue"] - f["cogs"] - f["overhead"] - f["utilities"]
    return out


def _money_row(f: dict) -> dict:
    return {"bills": f["bills"], "footfall": f["footfall"], "cogs_incomplete": f["cogs_incomplete"],
            **{k: _r(f[k]) for k in FIGURES}, "expense": _r(f["cogs"] + f["overhead"] + f["utilities"]),
            "net_profit_paise": f["net_profit"]}


async def owner_overview(p: Principal, start: date, end: date) -> dict:
    """Owner: every location of THIS entity side by side plus a consolidated total (blueprint v3 §2).

    Scope is the corporate entity of the restaurant the owner is logged in to (its group), never another one:
      - the chain's owner of record (groups.owner_user_id) sees EVERY outlet of the chain, stopped ones and
        pending (not yet opened) ones included, whether or not they hold a membership there;
      - any other owner sees the outlets of this chain where they hold an active owner membership;
      - an independent venue is a single location.
    Outlets with no activity in the window show explicit zeros (zero-state baseline), never disappear.
    Expense = COGS + operational overhead + utility bills."""
    db = p.session
    group = p.group or p.restaurant.group
    if start > end:
        start, end = end, start
    if (end - start).days > MAX_RANGE_DAYS:
        start = end - timedelta(days=MAX_RANGE_DAYS)
    chain_owner = group.owner_user_id is not None and group.owner_user_id == p.user.id
    q = select(Restaurant).where(Restaurant.group_id == group.id)
    if not chain_owner:
        q = q.join(Membership, Membership.restaurant_id == Restaurant.id).where(
            Membership.user_id == p.user.id, Membership.role == Role.owner, Membership.active.is_(True))
    rows = (await db.scalars(q.order_by(Restaurant.name))).all()
    ids = [r.id for r in rows]
    figs = await figures(db, ids, start, end)
    low = dict.fromkeys(ids, 0) | dict((await db.execute(  # stock state, every outlet in one grouped pass
        select(Ingredient.restaurant_id, func.count())
        .where(Ingredient.restaurant_id.in_(ids), Ingredient.archived.is_(False),
               Ingredient.stock_cached <= Ingredient.reorder_level)
        .group_by(Ingredient.restaurant_id))).all()) if ids else {}
    locations = [{"restaurant_id": r.id, "name": r.name, "slug": r.slug, "active": r.active,
                  "status": "active" if r.active else "stopped", "current": r.id == p.restaurant_id,
                  "low_stock": low[r.id], **_money_row(figs[r.id])} for r in rows]
    if chain_owner and group.kind == "chain":
        for po in await db.scalars(select(PendingOutlet).where(PendingOutlet.group_id == group.id)
                                   .order_by(PendingOutlet.name)):
            locations.append({"restaurant_id": None, "name": po.name, "slug": po.slug, "active": False,
                              "status": "pending", "current": False, "low_stock": 0, **_money_row(_zero())})
    total = _sum(figs.values())
    sub_owner = None if chain_owner or group.kind != "chain" else await db.scalar(
        select(ChainSubOwner).where(ChainSubOwner.group_id == group.id, ChainSubOwner.user_id == p.user.id))
    role = ("independent" if group.kind == "independent" else "master" if chain_owner
            else "sub_owner" if sub_owner else "outlet_owner")
    return {"start": start, "end": end, "scope": "independent" if group.kind == "independent" else "chain",
            "entity_name": group.name, "chain_owner": chain_owner, "role": role,
            "region": (sub_owner.region or None) if sub_owner else None, "locations": locations,
            "regions": await _regions(db, group, rows, figs) if role == "master" else [],
            "total": {**_money_row(total), "low_stock": sum(low.values())},
            "recent_bills": await _recent_bills(db, rows)}


async def _recent_bills(db, rows, limit: int = 12) -> list[dict]:
    """The latest bills across every outlet in scope, newest first: one transaction log for the whole view."""
    if not rows:
        return []
    names = {r.id: r.name for r in rows}
    bills = (await db.scalars(select(Bill).where(Bill.restaurant_id.in_(names))
                              .order_by(Bill.created_at.desc()).limit(limit))).all()
    return [{"id": b.id, "outlet": names[b.restaurant_id], "bill_no": f"{b.financial_year}/{b.number}",
             "total": _r(b.total_paise), "payment_mode": b.payment_mode, "voided": b.voided,
             "created_at": b.created_at} for b in bills]


def _sum(figs) -> dict:
    total = _zero()
    for f in figs:
        for k in ("bills", "footfall", *FIGURES):
            total[k] += f[k]
        total["cogs_incomplete"] |= f["cogs_incomplete"]
    return total


async def _regions(db, group, rows, figs: dict) -> list[dict]:
    """Master owner: the chain split by sub-owner (regional rollup), plus the outlets the master runs directly.
    Each region's total is the sum of its outlets, so the regions add up to the chain total."""
    subs = (await db.execute(select(ChainSubOwner, User.name).join(User, User.id == ChainSubOwner.user_id)
                             .where(ChainSubOwner.group_id == group.id).order_by(ChainSubOwner.created_at))).all()
    scope = dict((await db.execute(select(OutletScope.restaurant_id, OutletScope.sub_owner_id)
                                   .where(OutletScope.group_id == group.id))).all())
    out = []
    for s, name in subs:
        ids = [r.id for r in rows if scope.get(r.id) == s.id]
        out.append({"sub_owner_id": s.id, "name": s.region or name, "owner_name": name,
                    "restaurant_ids": ids, "total": _money_row(_sum(figs[i] for i in ids))})
    direct = [r.id for r in rows if r.id not in scope]
    if subs and direct:
        out.append({"sub_owner_id": None, "name": "Run by the master owner", "owner_name": None,
                    "restaurant_ids": direct, "total": _money_row(_sum(figs[i] for i in direct))})
    return out
