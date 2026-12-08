"""Guarded tenant purge: stopped first, bills exported within 24 h, typed confirmation; then every row of the
tenant is gone in one transaction while every other tenant is untouched."""
import csv
import io
import uuid
import zipfile
from datetime import timedelta

import psycopg
import pytest

from app.utils.time import now_utc
from tests.conftest import SYNC_DSN
from tests.test_billing_inventory import setup_sample

ADMIN = "/api/v1/admin"


def _db(sql: str, *args):
    with psycopg.connect(SYNC_DSN, autocommit=True) as conn:
        cur = conn.execute(sql, args)
        return cur.fetchall() if cur.description else []


def _tenant_tables() -> list[str]:
    return [t for t, in _db("SELECT table_name FROM information_schema.columns WHERE column_name = 'restaurant_id'"
                            " AND table_schema = 'public' AND table_name <> 'audit_log' ORDER BY 1")]


def _counts(rid) -> dict[str, int]:
    return {t: _db(f"SELECT count(*) FROM {t} WHERE restaurant_id = %s", rid)[0][0] for t in _tenant_tables()}


async def _activity(login, key: str) -> None:
    """Menu, recipes, a stock purchase, a paid bill with a customer, an order, an expense, a shift."""
    if key == "A":
        m, dishes = await setup_sample(login)
    else:
        m = await login(key, "manager")
        await m.post("/api/v1/menu/sample")
        dishes = {d["name"]: d["id"] for d in (await m.get("/api/v1/menu/dishes")).json()}
    dish = next(iter(dishes.values()))
    table = (await m.post("/api/v1/tables", json={"number": 1})).json()
    r = await m.post("/api/v1/orders", json={"table_id": table["id"], "items": [{"dish_id": dish, "quantity": 1}],
                                             "idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 201, r.text
    r = await (await login(key, "cashier")).post("/api/v1/bills", json={
        "items": [{"dish_id": dish, "quantity": 2}], "payment_mode": "cash", "customer_phone": "9812345678",
        "whatsapp_consent": True, "idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 201, r.text
    await m.post("/api/v1/expenses", json={"category": "electricity", "amount": "1200.00",
                                           "spent_on": now_utc().date().isoformat()})
    await (await login(key, "waiter")).patch("/api/v1/staff/me/duty", json={"on_duty": True})


async def _stop(admin, rid):
    r = await admin.patch(f"{ADMIN}/restaurants/{rid}", json={"active": False, "reason": "closing"})
    assert r.status_code == 200


async def test_purge_refusals_in_order(world, login):
    admin = await login(None, "super_admin")
    rid = world.restaurants["A"]
    r = await admin.post(f"{ADMIN}/restaurants/{rid}/purge", json={"confirm": "rest-a"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_STOPPED"
    await _stop(admin, rid)
    r = await admin.post(f"{ADMIN}/restaurants/{rid}/purge", json={"confirm": "rest-a"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "EXPORT_REQUIRED"
    assert (await admin.get(f"{ADMIN}/restaurants/{rid}/export.zip")).status_code == 200
    r = await admin.post(f"{ADMIN}/restaurants/{rid}/purge", json={"confirm": "Restaurant A"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "CONFIRM_MISMATCH"
    # an export older than 24 hours no longer counts
    _db("UPDATE restaurants SET last_export_at = %s WHERE id = %s", now_utc() - timedelta(hours=25), rid)
    r = await admin.post(f"{ADMIN}/restaurants/{rid}/purge", json={"confirm": "rest-a"})
    assert r.json()["error"]["code"] == "EXPORT_REQUIRED"
    assert _db("SELECT count(*) FROM restaurants WHERE id = %s", rid) == [(1,)]


@pytest.mark.parametrize("role", ["owner", "manager", "cashier"])
async def test_purge_and_export_are_super_admin_only(world, login, role):
    c = await login("B", role)
    rid = world.restaurants["A"]
    assert (await c.get(f"{ADMIN}/restaurants/{rid}/export.zip")).status_code == 403
    assert (await c.post(f"{ADMIN}/restaurants/{rid}/purge", json={"confirm": "rest-a"})).status_code == 403
    assert (await c.post(f"{ADMIN}/chains/{world.group_id}/purge", json={"confirm": "Group G"})).status_code == 403


async def test_export_zip_holds_every_bill(world, login):
    await _activity(login, "A")
    admin = await login(None, "super_admin")
    r = await admin.get(f"{ADMIN}/restaurants/{world.restaurants['A']}/export.zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    bills = list(csv.DictReader(io.StringIO(zf.read("bills.csv").decode())))
    lines = list(csv.DictReader(io.StringIO(zf.read("bill_lines.csv").decode())))
    assert len(bills) == 1 and bills[0]["bill_number"] == "1" and bills[0]["customer_phone"] == "9812345678"
    assert len(lines) == 1 and lines[0]["quantity"] == "2"
    assert _db("SELECT action FROM audit_log WHERE action = 'tenant.exported'") == [("tenant.exported",)]


async def test_outlet_purge_removes_everything_of_a_and_nothing_of_b(world, login):
    await _activity(login, "A")
    await _activity(login, "B")
    a, b = world.restaurants["A"], world.restaurants["B"]
    before_a, before_b = _counts(a), _counts(b)
    assert before_a["bills"] and before_a["stock_movements"] and before_a["customers"] and before_a["orders"]
    admin = await login(None, "super_admin")
    await _stop(admin, a)
    await admin.get(f"{ADMIN}/restaurants/{a}/export.zip")
    r = await admin.post(f"{ADMIN}/restaurants/{a}/purge", json={"confirm": "rest-a"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Restaurant A" and r.json()["bills"] == 1 and r.json()["logins_removed"] == 5

    assert all(n == 0 for n in _counts(a).values()), _counts(a)
    assert _counts(b) == before_b
    assert _db("SELECT count(*) FROM restaurants WHERE id = %s", a) == [(0,)]
    assert _db("SELECT name FROM groups") == [("Group G",)]  # an outlet purge keeps the chain
    # A's staff logins are gone, B's and the super admin are not
    assert _db("SELECT count(*) FROM users WHERE id = ANY(%s)", [world.users[("A", r)] for r in
                                                                  ("waiter", "manager", "owner")]) == [(0,)]
    assert _db("SELECT count(*) FROM users WHERE id = %s", world.users[("B", "manager")]) == [(1,)]
    assert _db("SELECT count(*) FROM users WHERE is_super_admin") == [(1,)]
    # history kept: A's earlier audit rows remain, detached; one purge row with name and code only
    kept = _db("SELECT restaurant_id FROM audit_log WHERE entity_id = %s AND action <> 'tenant.purged'", a)
    assert kept and all(rid is None for rid, in kept)
    (detail,), = _db("SELECT detail::text FROM audit_log WHERE action = 'tenant.purged'")
    assert "rest-a" in detail and "9812345678" not in detail
    # B keeps working
    assert (await (await login("B", "manager")).get("/api/v1/dashboard/hub")).status_code == 200


async def test_independent_venue_purge_takes_its_group(world, login):
    _db("UPDATE groups SET kind = 'chain'")
    gid = uuid.uuid4()
    rid = uuid.uuid4()
    solo_owner = uuid.uuid4()
    _db("INSERT INTO users (id, name, password_hash, active, is_super_admin, token_version)"
        " VALUES (%s, 'Solo Boss', 'x', true, false, 0)", solo_owner)
    _db("INSERT INTO groups (id, name, kind, active, version, owner_user_id)"
        " VALUES (%s, 'Solo', 'independent', false, 1, %s)", gid, solo_owner)
    _db("INSERT INTO restaurants (id, group_id, name, slug, active, last_export_at)"
        " VALUES (%s, %s, 'Solo', 'solo', true, now())", rid, gid)
    _db("INSERT INTO memberships (id, user_id, restaurant_id, role, username, active, on_duty)"
        " VALUES (gen_random_uuid(), %s, %s, 'owner', 'owner', true, false)", solo_owner, rid)
    admin = await login(None, "super_admin")
    r = await admin.post(f"{ADMIN}/restaurants/{rid}/purge", json={"confirm": "solo"})
    assert r.status_code == 200 and r.json()["kind"] == "independent"
    assert _db("SELECT count(*) FROM groups WHERE id = %s", gid) == [(0,)]
    assert _db("SELECT count(*) FROM users WHERE id = %s", solo_owner) == [(0,)]  # its owner had nothing else


async def test_chain_purge(world, login):
    await _activity(login, "A")
    await _activity(login, "B")
    # the chain's master owner also owns an independent venue: that login must survive
    gid, rid = uuid.uuid4(), uuid.uuid4()
    owner = world.master_id
    _db("INSERT INTO groups (id, name, kind, active, version, owner_user_id)"
        " VALUES (%s, 'Solo', 'independent', true, 1, %s)", gid, owner)
    _db("INSERT INTO restaurants (id, group_id, name, slug, active) VALUES (%s, %s, 'Solo', 'solo', true)", rid, gid)
    _db("INSERT INTO memberships (id, user_id, restaurant_id, role, username, active, on_duty)"
        " VALUES (gen_random_uuid(), %s, %s, 'owner', 'owner', true, false)", owner, rid)

    admin = await login(None, "super_admin")
    chain = f"{ADMIN}/chains/{world.group_id}"
    r = await admin.post(f"{chain}/purge", json={"confirm": "Group G"})
    assert r.json()["error"]["code"] == "NOT_STOPPED"
    assert (await admin.patch(f"{ADMIN}/groups/{world.group_id}", json={"active": False})).status_code == 200
    r = await admin.post(f"{chain}/purge", json={"confirm": "Group G"})
    assert r.json()["error"]["code"] == "EXPORT_REQUIRED"
    r = await admin.get(f"{chain}/export.zip")
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert {"rest-a/bills.csv", "rest-b/bills.csv"} <= set(names)
    r = await admin.post(f"{chain}/purge", json={"confirm": "group g"})
    assert r.json()["error"]["code"] == "CONFIRM_MISMATCH"
    r = await admin.post(f"{chain}/purge", json={"confirm": "Group G"})
    assert r.status_code == 200, r.text
    assert sorted(r.json()["outlets"]) == ["rest-a", "rest-b"] and r.json()["bills"] == 2

    for key in ("A", "B"):
        assert all(n == 0 for n in _counts(world.restaurants[key]).values())
    assert _db("SELECT name FROM groups") == [("Solo",)]
    assert _db("SELECT count(*) FROM users WHERE id = %s", owner) == [(1,)]  # still owns Solo
    assert _db("SELECT count(*) FROM memberships WHERE restaurant_id = %s", rid) == [(1,)]
    assert _db("SELECT count(*) FROM users") == [(2,)]  # the super admin + Solo's owner


async def test_stock_ledger_stays_append_only_outside_a_purge(world, login):
    await _activity(login, "A")
    with psycopg.connect(SYNC_DSN, autocommit=True) as conn:
        with pytest.raises(psycopg.errors.RaiseException):
            conn.execute("DELETE FROM stock_movements")
        with pytest.raises(psycopg.errors.RaiseException):
            conn.execute("UPDATE stock_movements SET note = note")
        conn.execute("SET app.purge = 'on'")  # even with the flag, UPDATE stays blocked
        with pytest.raises(psycopg.errors.RaiseException):
            conn.execute("UPDATE stock_movements SET note = note")
