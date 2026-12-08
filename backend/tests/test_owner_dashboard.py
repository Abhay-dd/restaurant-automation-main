"""Owner dashboard scope: a chain owner sees their chain's outlets (per-outlet cards + consolidated total);
an independent venue is a single location; an owner of several entities never sees one from another."""
import uuid

import pytest

from app.db import SessionLocal
from app.models import Group, Membership, Restaurant, Role

OWNER = "/api/v1/dashboard/owner"


async def _sale(client, qty: int = 1) -> None:
    if not (await client.get("/api/v1/menu/dishes")).json():
        await client.post("/api/v1/menu/sample")
    dish = (await client.get("/api/v1/menu/dishes")).json()[0]
    r = await client.post("/api/v1/bills", json={"items": [{"dish_id": dish["id"], "quantity": qty}],
                                                 "payment_mode": "cash", "idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 201, r.text


async def _independent_for_master(world) -> str:
    """An independent venue, also owned by Group G's master. Returns its slug."""
    async with SessionLocal() as db:
        g = Group(name="Solo Dhaba", kind="independent", owner_user_id=world.master_id)
        r = Restaurant(group=g, name="Solo Dhaba", slug="solo-dhaba")
        db.add_all([g, r])
        await db.flush()
        db.add(Membership(user_id=world.master_id, restaurant_id=r.id, role=Role.owner, username="master"))
        await db.commit()
    return "solo-dhaba"


async def _login_slug(slug: str, username: str = "master"):
    import httpx

    from app.main import app
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    r = await c.post("/api/v1/auth/login", json={"identifier": username, "password": "password123",
                                                 "restaurant_slug": slug})
    assert r.status_code == 200, r.text
    return c


async def test_chain_owner_sees_every_outlet_and_totals_add_up(world, login):
    await _sale(await login("A", "manager"), 2)
    await _sale(await login("B", "manager"), 1)
    r = (await (await login("A", "master")).get(OWNER)).json()
    assert r["scope"] == "chain" and r["entity_name"] == "Group G"
    assert [loc["name"] for loc in r["locations"]] == ["Restaurant A", "Restaurant B"]
    for loc in r["locations"]:
        assert {"revenue", "expense", "net_profit", "bills"} <= loc.keys()
    rev = sum(float(loc["revenue"]) for loc in r["locations"])
    exp = sum(float(loc["expense"]) for loc in r["locations"])
    net = sum(float(loc["net_profit"]) for loc in r["locations"])
    assert float(r["total"]["revenue"]) == pytest.approx(rev) and rev > 0
    assert float(r["total"]["expense"]) == pytest.approx(exp)
    assert float(r["total"]["net_profit"]) == pytest.approx(net)
    assert r["total"]["bills"] == 2  # one bill per outlet
    # expense = cogs + overhead + utilities, per outlet
    for loc in r["locations"]:
        parts = float(loc["cogs"]) + float(loc["overhead"]) + float(loc["utilities"])
        assert float(loc["expense"]) == pytest.approx(parts)
        assert float(loc["net_profit"]) == pytest.approx(float(loc["revenue"]) - parts)


async def test_owner_of_chain_and_independent_never_mixes_entities(world, login):
    slug = await _independent_for_master(world)
    at_chain = (await (await login("A", "master")).get(OWNER)).json()
    assert [loc["name"] for loc in at_chain["locations"]] == ["Restaurant A", "Restaurant B"]
    assert "Solo Dhaba" not in str(at_chain)

    solo = await _login_slug(slug)
    try:
        at_solo = (await solo.get(OWNER)).json()
    finally:
        await solo.aclose()
    assert at_solo["scope"] == "independent" and at_solo["entity_name"] == "Solo Dhaba"
    assert [loc["name"] for loc in at_solo["locations"]] == ["Solo Dhaba"]
    assert "Restaurant A" not in str(at_solo) and "Restaurant B" not in str(at_solo)


async def test_outlet_owner_without_chain_membership_sees_only_their_outlet(world, login):
    r = (await (await login("B", "owner")).get(OWNER)).json()
    assert [loc["name"] for loc in r["locations"]] == ["Restaurant B"]


@pytest.mark.parametrize("role", ["manager", "waiter", "kitchen", "cashier"])
async def test_only_owners_get_the_overview(world, login, role):
    assert (await (await login("A", role)).get(OWNER)).status_code == 403


# ---------- owner of record: every outlet of the chain, zero-state baseline, one grouped pass ----------

def _db(sql: str, *args):
    import psycopg

    from tests.conftest import SYNC_DSN
    with psycopg.connect(SYNC_DSN, autocommit=True) as conn:
        cur = conn.execute(sql, args)
        return cur.fetchall() if cur.description else []


ZERO = {"revenue": "0.00", "expense": "0.00", "net_profit": "0.00", "cogs": "0.00", "overhead": "0.00",
        "utilities": "0.00", "bills": 0, "footfall": 0, "net_profit_paise": 0, "cogs_incomplete": False}


async def test_owner_of_record_sees_every_outlet_with_explicit_zero_state(world, login):
    await _sale(await login("A", "manager"), 2)
    admin = await login(None, "super_admin")
    r = await admin.post(f"/api/v1/admin/chains/{world.group_id}/outlets",
                         json={"name": "Coming Soon", "slug": "rest-c", "provision_now": False})
    assert r.status_code in (200, 201), r.text
    o = (await (await login("A", "master")).get(OWNER)).json()
    assert o["chain_owner"] is True
    locs = {loc["name"]: loc for loc in o["locations"]}
    assert set(locs) == {"Restaurant A", "Restaurant B", "Coming Soon"}  # no outlet omitted
    for name, status in (("Restaurant B", "active"), ("Coming Soon", "pending")):
        assert locs[name]["status"] == status
        assert {k: locs[name][k] for k in ZERO} == ZERO  # explicit zeros, never missing or null
    assert all(v is not None for loc in o["locations"] for k, v in loc.items() if k in ZERO)
    assert locs["Restaurant A"]["footfall"] == 1 and float(locs["Restaurant A"]["revenue"]) > 0
    assert o["total"]["revenue"] == locs["Restaurant A"]["revenue"] and o["total"]["footfall"] == 1


async def test_stopped_outlet_stays_in_the_portfolio(world, login):
    admin = await login(None, "super_admin")
    await admin.patch(f"/api/v1/admin/restaurants/{world.restaurants['B']}", json={"active": False})
    o = (await (await login("A", "master")).get(OWNER)).json()
    b = next(loc for loc in o["locations"] if loc["name"] == "Restaurant B")
    assert b["status"] == "stopped" and b["revenue"] == "0.00"


async def test_empty_window_is_all_zero_not_an_error(world, login):
    o = (await (await login("A", "master")).get(OWNER, params={"start": "2020-01-01", "end": "2020-01-31"})).json()
    assert len(o["locations"]) == 2 and all({k: loc[k] for k in ZERO} == ZERO for loc in o["locations"])
    assert {k: o["total"][k] for k in ZERO} == ZERO


async def test_grouped_figures_match_each_outlets_own_summary(world, login):
    """The one-pass engine gives exactly what each outlet's manager sees (voids, expenses and COGS included)."""
    from tests.test_billing_inventory import setup_sample
    m, dishes = await setup_sample(login)
    cashier = await login("A", "cashier")
    bills = []
    for qty in (1, 3, 2):
        r = await cashier.post("/api/v1/bills", json={"items": [{"dish_id": dishes["Masala Fries"], "quantity": qty}],
                                                      "payment_mode": "upi", "idempotency_key": uuid.uuid4().hex})
        bills.append(r.json()["id"])
    await m.post(f"/api/v1/bills/{bills[1]}/void", json={"reason": "wrong table"})
    today = (await m.get("/api/v1/dashboard/summary")).json()["to"]
    for cat, amount in (("electricity", "1200.50"), ("salary", "15000"), ("rent", "40000")):
        body = {"category": cat, "amount": amount, "expense_date": today}
        if cat == "salary":
            body["salary_role"] = "waiter"
        assert (await m.post("/api/v1/expenses", json=body)).status_code == 201
    b_manager = await login("B", "manager")
    await _sale(b_manager, 4)
    o = (await (await login("A", "master")).get(OWNER)).json()
    for key, mgr in (("A", m), ("B", b_manager)):
        s = (await mgr.get("/api/v1/dashboard/summary")).json()
        loc = next(x for x in o["locations"] if x["name"] == f"Restaurant {key}")
        assert (loc["revenue"], loc["cogs"], loc["overhead"], loc["utilities"], loc["net_profit"], loc["bills"]) == \
            (s["gross_revenue"], s["cogs"], s["overhead"], s["utilities"], s["net_profit"], s["bills"])
    assert o["total"]["bills"] == 3  # two live bills at A (one voided) + one at B


async def test_owner_of_record_never_sees_another_chain(world, login):
    admin = await login(None, "super_admin")
    r = await admin.post("/api/v1/admin/chains", json={
        "name": "Other Chain", "owner": {"name": "Other Boss"},
        "outlets": [{"name": "Other Outlet", "slug": "other-outlet"}]})
    assert r.status_code == 201, r.text
    o = (await (await login("A", "master")).get(OWNER)).json()
    assert [loc["name"] for loc in o["locations"]] == ["Restaurant A", "Restaurant B"]
    assert "Other" not in str(o)


async def test_outlet_owner_who_is_not_owner_of_record_keeps_outlet_scope(world, login):
    # the master holds the chain; B's owner is B's sub-owner and only runs B
    o = (await (await login("B", "owner")).get(OWNER)).json()
    assert o["chain_owner"] is False and [loc["name"] for loc in o["locations"]] == ["Restaurant B"]


async def test_master_owner_is_the_chains_single_owner_of_record(world, login):
    """Unified master owner: the chain's owner of record is one user who holds owner access at every outlet;
    the database refuses a chain without one, or one whose master lacks an outlet."""
    import psycopg
    (owner_id,), = _db("SELECT owner_user_id FROM groups WHERE id = %s", world.group_id)
    assert owner_id == world.master_id
    assert {r for r, in _db("SELECT restaurant_id FROM memberships WHERE user_id = %s AND role = 'owner' "
                            "AND active", world.master_id)} == set(world.restaurants.values())
    with pytest.raises(psycopg.errors.CheckViolation):
        _db("UPDATE groups SET owner_user_id = NULL WHERE id = %s", world.group_id)
    with pytest.raises(psycopg.errors.CheckViolation, match="master owner must have access"):
        _db("UPDATE memberships SET active = false WHERE user_id = %s AND restaurant_id = %s",
            world.master_id, world.restaurants["B"])
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _db("DELETE FROM users WHERE id = %s", world.master_id)
    o = (await (await login("B", "master")).get(OWNER)).json()  # same view from either outlet: no context switch
    assert o["role"] == "master" and [loc["name"] for loc in o["locations"]] == ["Restaurant A", "Restaurant B"]


async def test_no_fragmented_owner_at_a_chain_outlet(world):
    """A second, unassigned owner at a chain outlet is refused by the database (checked at commit)."""
    import psycopg
    with pytest.raises(psycopg.errors.CheckViolation, match="OUTLET_OWNER"):
        _db("INSERT INTO memberships (id, user_id, restaurant_id, role, username, active, on_duty, created_at) "
            "VALUES (gen_random_uuid(), %s, %s, 'owner', 'stray', true, false, now())",
            world.users[("A", "owner")], world.restaurants["B"])
    # ... but the outlet's assigned sub-owner, or a manager, is fine
    _db("INSERT INTO memberships (id, user_id, restaurant_id, role, username, active, on_duty, created_at) "
        "VALUES (gen_random_uuid(), %s, %s, 'manager', 'amgr', true, false, now())",
        world.users[("A", "owner")], world.restaurants["B"])


# ---------- unified data plane: stock + transactions roll up; switch outlets without signing in again ----------

async def test_master_view_rolls_up_stock_and_recent_bills(world, login):
    await _sale(await login("A", "manager"), 1)
    await _sale(await login("B", "manager"), 2)
    b = await login("B", "manager")
    r = await b.post("/api/v1/ingredients", json={"name": "Paneer", "base_unit": "g", "reorder_level": 500})
    assert r.status_code == 201, r.text
    o = (await (await login("A", "master")).get(OWNER)).json()
    locs = {loc["name"]: loc for loc in o["locations"]}
    assert locs["Restaurant B"]["low_stock"] >= 1 and o["total"]["low_stock"] == sum(
        loc["low_stock"] for loc in o["locations"])
    assert {x["outlet"] for x in o["recent_bills"]} == {"Restaurant A", "Restaurant B"}
    times = [x["created_at"] for x in o["recent_bills"]]
    assert times == sorted(times, reverse=True)
    # a sub-owner's log holds only their own outlet's bills
    sub = (await (await login("A", "owner")).get(OWNER)).json()
    assert {x["outlet"] for x in sub["recent_bills"]} == {"Restaurant A"}


async def test_master_switches_outlets_without_signing_in_again(world, login):
    c = await login("A", "master")
    outlets = (await c.get("/api/v1/auth/outlets")).json()
    assert [(o["name"], o["current"], o["role"]) for o in outlets] == [
        ("Restaurant A", True, "owner"), ("Restaurant B", False, "owner")]
    r = await c.post("/api/v1/auth/switch", json={"restaurant_id": str(world.restaurants["B"])})
    assert r.status_code == 200 and r.json()["restaurant"]["slug"] == "rest-b"
    me = (await c.get("/api/v1/auth/me")).json()
    assert me["restaurant"]["slug"] == "rest-b" and me["role"] == "owner"
    assert (await c.get("/api/v1/staff")).json()  # works at B now, B's staff
    assert {s["user_id"] for s in (await c.get("/api/v1/staff")).json()} >= {str(world.users[("B", "manager")])}


async def test_switch_never_crosses_entities_or_scopes(world, login):
    # a sub-owner of A has no access to B
    a_owner = await login("A", "owner")
    assert [o["name"] for o in (await a_owner.get("/api/v1/auth/outlets")).json()] == ["Restaurant A"]
    r = await a_owner.post("/api/v1/auth/switch", json={"restaurant_id": str(world.restaurants["B"])})
    assert r.status_code == 404 and r.json()["error"]["code"] == "OUTLET_NOT_AVAILABLE"
    # the master also owns an independent venue: not reachable from inside the chain
    slug = await _independent_for_master(world)
    (solo_id,), = _db("SELECT id FROM restaurants WHERE slug = %s", slug)
    m = await login("A", "master")
    assert "Solo Dhaba" not in str((await m.get("/api/v1/auth/outlets")).json())
    assert (await m.post("/api/v1/auth/switch", json={"restaurant_id": str(solo_id)})).status_code == 404
    # a stopped outlet is not offered
    admin = await login(None, "super_admin")
    await admin.patch(f"/api/v1/admin/restaurants/{world.restaurants['B']}", json={"active": False})
    assert [o["name"] for o in (await m.get("/api/v1/auth/outlets")).json()] == ["Restaurant A"]
    assert (await admin.get("/api/v1/auth/outlets")).json() == []
