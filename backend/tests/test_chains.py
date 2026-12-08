"""Super admin: Enterprise Chains (outlets now / pending, versions, re-link, merge, consolidated ledger) and
Independent Venues (single entity, no chain fields), kept apart."""
import uuid

import psycopg
import pytest

from tests.conftest import PASSWORD, SYNC_DSN
from tests.test_billing_inventory import setup_sample


def owner(u="chainboss", email=None):
    return {"name": "Chain Boss", "username": u, "password": PASSWORD, "email": email}


MASTER = {"name": "Chain Boss"}  # chains take only the master's display name: credentials are generated


async def _admin(login):
    return await login(None, "super_admin")


async def test_chain_with_live_and_pending_outlets(world, login, anon):
    a = await _admin(login)
    r = await a.post("/api/v1/admin/chains", json={
        "name": "Spice Route Group", "owner": MASTER,
        "gstin": "29ABCDE1234F1Z5", "settlement_upi": "spiceroute@okhdfc",
        "outlets": [{"name": "Spice Route Indiranagar", "slug": "spice-indiranagar"},
                    {"name": "Spice Route Whitefield", "slug": "spice-whitefield", "provision_now": False,
                     "note": "opens in Feb"}]})
    assert r.status_code == 201, r.text
    c = r.json()
    assert (c["outlets"], c["pending_outlets"], c["version"]) == (1, 1, 1)
    assert c["owner_name"] == "Chain Boss" and c["gstin"] == "29ABCDE1234F1Z5"
    assert [v["action"] for v in c["versions"]] == ["created"]
    creds = c["master_credentials"]
    assert creds["login_id"] == "spice_route_group_master" and creds["username"] == "owner"
    # the chain owner can log in to the live outlet with the master ID alone (no restaurant code)
    login_r = await anon.post("/api/v1/auth/login", json={"identifier": creds["login_id"],
                                                          "password": creds["password"]})
    assert login_r.status_code == 200 and login_r.json()["restaurant"]["slug"] == "spice-indiranagar"
    # pending slugs are reserved
    dup = await a.post(f"/api/v1/admin/chains/{c['id']}/outlets", json={"name": "X", "slug": "spice-whitefield"})
    assert dup.status_code == 409
    # provision the pending outlet later: chain owner gets access, version bumps
    pid = c["pending_list"][0]["id"]
    r = await a.post(f"/api/v1/admin/chains/{c['id']}/pending/{pid}/provision")
    c = r.json()
    assert (c["outlets"], c["pending_outlets"], c["version"]) == (2, 0, 2)
    assert sorted(o["slug"] for o in c["versions"][0]["snapshot"]["outlets"]) == ["spice-indiranagar",
                                                                                  "spice-whitefield"]
    with psycopg.connect(SYNC_DSN) as conn:
        n = conn.execute("SELECT count(*) FROM memberships m JOIN restaurants r ON r.id = m.restaurant_id"
                         " WHERE r.slug LIKE 'spice-%%' AND m.role = 'owner'").fetchone()[0]
    assert n == 2
    # chain name only, every outlet deferred
    r = await a.post("/api/v1/admin/chains", json={"name": "Later Co", "owner": MASTER,
                                                   "outlets": [{"name": "First", "slug": "later-first",
                                                                "provision_now": False}]})
    assert (r.json()["outlets"], r.json()["pending_outlets"]) == (0, 1)
    rid = (await a.delete(f"/api/v1/admin/chains/{r.json()['id']}/pending/{r.json()['pending_list'][0]['id']}"))
    assert rid.json()["pending_outlets"] == 0 and rid.json()["versions"][0]["action"] == "pending_removed"


async def test_chain_validation(world, login):
    a = await _admin(login)
    base = {"name": "Bad", "owner": MASTER}
    assert (await a.post("/api/v1/admin/chains", json={**base, "gstin": "123"})).status_code == 422
    assert (await a.post("/api/v1/admin/chains", json={**base, "settlement_upi": "no-at-sign"})).status_code == 422
    two = [{"name": "X", "slug": "same"}, {"name": "Y", "slug": "same"}]
    assert (await a.post("/api/v1/admin/chains", json={**base, "outlets": two})).status_code == 422
    taken = [{"name": "X", "slug": world.slugs["A"]}]
    assert (await a.post("/api/v1/admin/chains", json={**base, "outlets": taken})).status_code == 409
    assert (await a.post("/api/v1/admin/chains", json={**base, "outlets": [{"name": "X", "slug": "admin"}]})
            ).status_code == 422


async def test_independent_venue_is_single_entity(world, login, anon):
    a = await _admin(login)
    body = {"name": "Dosa Corner", "slug": "dosa-corner", "owner": owner("dosa", "dosa@example.com"),
            "legal_name": "Dosa Corner LLP", "billing_email": "accounts@dosa.example.com"}
    r = await a.post("/api/v1/admin/independents", json=body)
    assert r.status_code == 201, r.text
    v = r.json()
    assert v["owner_username"] == "dosa" and v["legal_name"] == "Dosa Corner LLP" and v["active"]
    assert "outlets" not in v and "version" not in v
    # chain fields are not accepted
    bad = {**body, "slug": "dosa-two", "owner": owner("dosa2"), "outlets": []}
    assert (await a.post("/api/v1/admin/independents", json=bad)).status_code == 422
    # it never appears among chains, and cannot take a second restaurant
    assert "Dosa Corner" not in [c["name"] for c in (await a.get("/api/v1/admin/chains")).json()]
    assert [x["slug"] for x in (await a.get("/api/v1/admin/independents")).json()] == ["dosa-corner"]
    gid = next(g["id"] for g in (await a.get("/api/v1/admin/groups")).json() if g["name"] == "Dosa Corner")
    r = await a.post("/api/v1/admin/restaurants", json={"name": "Dosa 2", "slug": "dosa-2", "group_id": gid,
                                                        "owner": owner("dosa3")})
    assert r.status_code == 409 and r.json()["error"]["code"] == "INDEPENDENT_VENUE"
    # update: settlement + subscription + force-stop
    r = await a.patch(f"/api/v1/admin/independents/{v['id']}", json={
        "settlement_upi": "dosa@ybl", "subscription_plan": "basic", "paid_until": "2027-01-31",
        "active": False, "reason": "unpaid"})
    v = r.json()
    assert v["settlement_upi"] == "dosa@ybl" and v["paid_until"] == "2027-01-31" and v["active"] is False
    assert (await anon.post("/api/v1/auth/login", json={"identifier": "dosa@example.com",
                                                        "password": PASSWORD})).status_code == 401
    # a chain outlet is not an independent venue
    assert (await a.patch(f"/api/v1/admin/independents/{world.restaurants['A']}",
                          json={"phone": "9800000000"})).status_code == 404


async def test_relink_independent_into_chain_keeps_its_data(world, login, anon):
    a = await _admin(login)
    v = (await a.post("/api/v1/admin/independents", json={
        "name": "Chai Point", "slug": "chai-point", "owner": owner("chai", "chai@example.com"),
        "legal_name": "Chai Point Pvt Ltd"})).json()
    # give the venue some data: a menu and a bill
    chai = await anon.post("/api/v1/auth/login", json={"identifier": "chai@example.com", "password": PASSWORD})
    assert chai.status_code == 200
    with psycopg.connect(SYNC_DSN, autocommit=True) as conn:
        conn.execute("INSERT INTO categories (id, restaurant_id, name, sort_order) VALUES (gen_random_uuid(), %s,"
                     " 'Tea', 0)", (v["id"],))
    chain = (await a.post("/api/v1/admin/chains", json={
        "name": "Beverage Co", "owner": MASTER,
        "outlets": [{"name": "Bev 1", "slug": "bev-1"}]})).json()
    r = await a.post(f"/api/v1/admin/chains/{chain['id']}/relink", json={"restaurant_id": v["id"]})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["outlets"] == 2 and c["versions"][0]["action"] == "relinked" and c["version"] == 2
    assert v["id"] in [o["id"] for o in c["outlet_list"]]
    assert (await a.get("/api/v1/admin/independents")).json() == []  # no longer independent
    with psycopg.connect(SYNC_DSN) as conn:
        assert conn.execute("SELECT count(*) FROM categories WHERE restaurant_id = %s", (v["id"],)).fetchone()[0] == 1
        # archived venue entity keeps its settlement details
        assert conn.execute("SELECT legal_name FROM groups WHERE merged_into_id = %s",
                            (chain["id"],)).fetchone()[0] == "Chai Point Pvt Ltd"
    # both the venue's own owner and the chain owner can work in it
    assert (await anon.post("/api/v1/auth/login", json={"identifier": "chai@example.com",
                                                        "password": PASSWORD})).status_code == 200
    r = await anon.post("/api/v1/auth/login", json={"identifier": "chai", "password": PASSWORD,
                                                    "restaurant_slug": "chai-point"})
    assert r.status_code == 200
    r = await anon.post("/api/v1/auth/login", json={"identifier": "owner",
                                                    "password": chain["master_credentials"]["password"],
                                                    "restaurant_slug": "chai-point"})
    assert r.status_code == 200 and r.json()["role"] == "owner"
    again = await a.post(f"/api/v1/admin/chains/{chain['id']}/relink", json={"restaurant_id": v["id"]})
    assert again.status_code == 409


async def test_merge_chains_and_move_outlet(world, login):
    a = await _admin(login)
    t = (await a.post("/api/v1/admin/chains", json={"name": "Target", "owner": MASTER,
                                                    "outlets": [{"name": "T1", "slug": "t-1"}]})).json()
    s = (await a.post("/api/v1/admin/chains", json={"name": "Source", "owner": MASTER, "outlets": [
        {"name": "S1", "slug": "s-1"}, {"name": "S2", "slug": "s-2"},
        {"name": "S3", "slug": "s-3", "provision_now": False}]})).json()
    assert (await a.post(f"/api/v1/admin/chains/{t['id']}/merge", json={"source_chain_id": t["id"]})
            ).status_code == 422
    r = await a.post(f"/api/v1/admin/chains/{t['id']}/merge", json={"source_chain_id": s["id"]})
    m = r.json()
    assert (m["outlets"], m["pending_outlets"], m["versions"][0]["action"]) == (3, 1, "merged")
    assert [c["name"] for c in (await a.get("/api/v1/admin/chains")).json()].count("Source") == 0
    assert (await a.get(f"/api/v1/admin/chains/{s['id']}")).status_code == 404
    with psycopg.connect(SYNC_DSN) as conn:
        hist = conn.execute("SELECT action FROM chain_versions WHERE group_id = %s ORDER BY version",
                            (s["id"],)).fetchall()
    assert [h[0] for h in hist] == ["created", "merged_away"]  # source history kept
    # move one outlet of the world chain into Target: the world chain records it too
    r = await a.post(f"/api/v1/admin/chains/{t['id']}/relink", json={"restaurant_id": str(world.restaurants["B"])})
    assert r.json()["outlets"] == 4
    g = (await a.get(f"/api/v1/admin/chains/{world.group_id}")).json()
    assert g["outlets"] == 1 and g["versions"][0]["action"] == "outlet_moved_out"


async def test_super_admin_governance_view_has_no_financials(world, login):
    """Role matrix: the super admin governs (status, subscription, logins), the chain owner sees the money."""
    _, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    r = await c.post("/api/v1/bills", json={"items": [{"dish_id": dishes["Masala Fries"], "quantity": 2}],
                                            "payment_mode": "cash", "idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 201
    a = await _admin(login)
    await a.post(f"/api/v1/admin/chains/{world.group_id}/outlets",
                 json={"name": "Coming soon", "slug": "rest-c", "provision_now": False})
    await a.patch(f"/api/v1/admin/restaurants/{world.restaurants['B']}", json={"paid_until": "2020-01-01"})
    gov = (await a.get(f"/api/v1/admin/chains/{world.group_id}/governance")).json()
    rows = {x["name"]: x for x in gov["rows"]}
    assert rows["Restaurant A"]["status"] == "active" and rows["Restaurant A"]["last_sale_at"]
    assert rows["Restaurant A"]["staff_logins"] == 6  # 5 staff + the chain's master owner
    assert rows["Restaurant B"]["subscription_overdue"] and rows["Restaurant B"]["last_sale_at"] is None
    assert rows["Coming soon"]["status"] == "pending"
    assert gov["outlets"] == 2 and gov["overdue"] == 1
    for money in ("revenue", "total", "cogs", "overhead", "utilities", "net_profit", "sales", "bills"):
        assert money not in gov and all(money not in row for row in gov["rows"])
    assert r.json()["total"] not in str(gov)
    assert (await a.get(f"/api/v1/admin/chains/{world.group_id}/ledger")).status_code == 404  # gone


@pytest.mark.parametrize("path", ["/api/v1/admin/chains", "/api/v1/admin/independents"])
async def test_only_super_admin(world, login, path):
    for role in ("owner", "manager", "cashier"):
        c = await login("A", role)
        assert (await c.get(path)).status_code == 403
        assert (await c.post(path, json={})).status_code == 403
