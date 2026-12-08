"""Hierarchical chain ownership: a master owner sees every outlet; regional / sub-owners see only the outlets the
super admin assigned to them; re-scoping moves access at once without touching tenant data; the database refuses
a scope that crosses chains or gives an outlet two sub-owners."""
import uuid

import httpx
import psycopg
import pytest

from app.main import app
from tests.conftest import SYNC_DSN

ADMIN = "/api/v1/admin"
OWNER = "/api/v1/dashboard/owner"
PW = "password123"


def _db(sql: str, *args):
    with psycopg.connect(SYNC_DSN, autocommit=True) as conn:
        cur = conn.execute(sql, args)
        return cur.fetchall() if cur.description else []


def person(username: str, name: str | None = None) -> dict:
    return {"name": name or username.title(), "username": username, "password": PW}


MASTERS: dict[str, dict] = {}  # alias ("boss", "tboss") -> generated master credentials of that chain


def master(alias: str, response: dict) -> None:
    MASTERS[alias] = response["master_credentials"]


async def _as(slug: str, username: str) -> tuple[httpx.AsyncClient, int]:
    """Sign in at an outlet. A master alias signs in as `owner` with the chain's generated password."""
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    creds = MASTERS.get(username)
    body = ({"identifier": creds["username"], "password": creds["password"]} if creds
            else {"identifier": username, "password": PW})
    r = await c.post("/api/v1/auth/login", json={**body, "restaurant_slug": slug})
    return c, r.status_code


@pytest.fixture
async def chain(world, login):
    """Master `boss` + sub-owners `south` (n-1, n-2) and `west` (n-3 and pending n-4), created in one request."""
    admin = await login(None, "super_admin")
    r = await admin.post(f"{ADMIN}/chains", json={
        "name": "Nation Foods", "owner": {"name": "Boss"},
        "outlets": [{"name": "North One", "slug": "n-1"}, {"name": "North Two", "slug": "n-2"},
                    {"name": "North Three", "slug": "n-3"},
                    {"name": "North Four", "slug": "n-4", "provision_now": False}],
        "sub_owners": [{"owner": person("south"), "region": "South cluster", "outlet_slugs": ["n-1", "n-2"]},
                       {"owner": person("west"), "region": "West", "outlet_slugs": ["n-3", "n-4"]}]})
    assert r.status_code == 201, r.text
    master("boss", r.json())
    cid = r.json()["id"]
    own = (await admin.get(f"{ADMIN}/chains/{cid}/ownership")).json()
    ids = {o["slug"]: o["id"] for o in own["outlets"]}
    subs = {s["username"]: s["id"] for s in own["sub_owners"]}
    return {"admin": admin, "id": cid, "ids": ids, "subs": subs, "own": own}


async def _sale(slug: str, qty: int = 1) -> None:
    """The master owner adds the outlet's manager (once), who loads the sample menu and takes one payment."""
    boss, code = await _as(slug, "boss")
    assert code == 200
    await boss.post("/api/v1/staff", json={"name": "Mgr", "username": "mgr", "password": PW, "role": "manager"})
    await boss.aclose()
    m, code = await _as(slug, "mgr")
    assert code == 200
    if not (await m.get("/api/v1/menu/dishes")).json():
        await m.post("/api/v1/menu/sample")
    dish = (await m.get("/api/v1/menu/dishes")).json()[0]["id"]
    r = await m.post("/api/v1/bills", json={"items": [{"dish_id": dish, "quantity": qty}], "payment_mode": "cash",
                                            "idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 201, r.text
    await m.aclose()


async def test_allocation_at_creation(chain):
    own = chain["own"]
    assert own["master"]["username"] == "owner" and own["master"]["login_id"] == "nation_foods_master"
    by = {s["username"]: s for s in own["sub_owners"]}
    assert by["south"]["region"] == "South cluster"
    assert sorted(chain["ids"][k] for k in ("n-1", "n-2")) == sorted(by["south"]["restaurant_ids"])
    assert by["west"]["restaurant_ids"] == [chain["ids"]["n-3"]] and by["west"]["pending_ids"] == [chain["ids"]["n-4"]]


async def test_sub_owner_access_is_limited_to_their_perimeter(chain):
    for slug, ok in (("n-1", 200), ("n-2", 200), ("n-3", 401)):
        c, code = await _as(slug, "south")
        assert code == ok, slug
        await c.aclose()
    await _sale("n-1", 2)
    await _sale("n-3", 1)
    south, _ = await _as("n-1", "south")
    o = (await south.get(OWNER)).json()
    assert o["role"] == "sub_owner" and o["region"] == "South cluster" and o["chain_owner"] is False
    assert sorted(loc["name"] for loc in o["locations"]) == ["North One", "North Two"]
    assert "North Three" not in str(o) and "North Four" not in str(o) and o["regions"] == []
    assert o["total"]["bills"] == 1
    # their tenant APIs are the outlet's own: n-1's bills, never n-3's
    bills = (await south.get("/api/v1/bills")).json()
    assert len(bills) == 1
    await south.aclose()


async def test_master_rollup_by_region_adds_up(chain):
    await _sale("n-1", 2)
    await _sale("n-2", 1)
    await _sale("n-3", 3)
    boss, _ = await _as("n-1", "boss")
    o = (await boss.get(OWNER)).json()
    await boss.aclose()
    assert o["role"] == "master" and len(o["locations"]) == 4  # pending n-4 listed at zero
    regions = {r["name"]: r for r in o["regions"]}
    assert set(regions) == {"South cluster", "West"}  # every outlet is assigned: no master-run bucket
    assert regions["South cluster"]["total"]["bills"] == 2 and regions["West"]["total"]["bills"] == 1
    total = sum(float(r["total"]["revenue"]) for r in o["regions"])
    assert total == pytest.approx(float(o["total"]["revenue"])) and total > 0


async def test_rescope_moves_access_at_once_and_keeps_data(chain):
    await _sale("n-2", 1)
    south, code = await _as("n-2", "south")
    assert code == 200
    admin = chain["admin"]
    r = await admin.put(f"{ADMIN}/chains/{chain['id']}/scopes", json={"assignments": [
        {"outlet_id": chain["ids"]["n-2"], "sub_owner_id": chain["subs"]["west"]}]})
    assert r.status_code == 200, r.text
    assert (await south.get(OWNER)).status_code == 401  # the open session on n-2 ends at the next request
    await south.aclose()
    west, code = await _as("n-2", "west")
    assert code == 200
    o = (await west.get(OWNER)).json()
    assert sorted(loc["name"] for loc in o["locations"]) == ["North Three", "North Two"]
    assert o["total"]["bills"] == 1  # n-2's bill moved with the scope, nothing recreated
    await west.aclose()
    (n,), = _db("SELECT count(*) FROM bills WHERE restaurant_id = %s", chain["ids"]["n-2"])
    assert n == 1
    assert _db("SELECT action FROM audit_log WHERE action = 'chain.outlets_reassigned'")


async def test_back_to_master_and_remove_sub_owner(chain):
    admin = chain["admin"]
    r = await admin.patch(f"{ADMIN}/chains/{chain['id']}/sub-owners/{chain['subs']['south']}",
                          json={"restaurant_ids": [chain["ids"]["n-1"]], "region": "South"})
    body = r.json()
    south = next(s for s in body["sub_owners"] if s["username"] == "south")
    assert south["region"] == "South" and south["restaurant_ids"] == [chain["ids"]["n-1"]]
    assert next(o for o in body["outlets"] if o["slug"] == "n-2")["sub_owner_id"] is None  # back to the master
    c, code = await _as("n-2", "south")
    assert code == 401
    r = await admin.delete(f"{ADMIN}/chains/{chain['id']}/sub-owners/{chain['subs']['south']}")
    assert r.status_code == 200 and [s["username"] for s in r.json()["sub_owners"]] == ["west"]
    c, code = await _as("n-1", "south")
    assert code == 401
    boss, _ = await _as("n-1", "boss")
    regions = {x["name"] for x in (await boss.get(OWNER)).json()["regions"]}
    assert regions == {"West", "Run by the master owner"}
    await boss.aclose()


async def test_pending_outlet_allocated_before_opening(chain):
    admin = chain["admin"]
    pid = chain["ids"]["n-4"]
    r = await admin.post(f"{ADMIN}/chains/{chain['id']}/pending/{pid}/provision")
    assert r.status_code == 200, r.text
    c, code = await _as("n-4", "west")
    assert code == 200
    await c.aclose()
    c, code = await _as("n-4", "south")
    assert code == 401


async def test_add_sub_owner_later_and_validation(chain, world):
    admin = chain["admin"]
    r = await admin.post(f"{ADMIN}/chains/{chain['id']}/sub-owners", json={
        "owner": person("east"), "region": "East", "restaurant_ids": [chain["ids"]["n-3"]]})
    assert r.status_code == 201, r.text
    assert next(o for o in r.json()["outlets"] if o["slug"] == "n-3")["sub_owner_id"] == \
        next(s["id"] for s in r.json()["sub_owners"] if s["username"] == "east")  # taken over from west
    # a username already used in the chain, and the master's own
    r = await admin.post(f"{ADMIN}/chains/{chain['id']}/sub-owners", json={"owner": person("south")})
    assert r.status_code == 409 and r.json()["error"]["code"] == "USERNAME_TAKEN"
    r = await admin.post(f"{ADMIN}/chains/{chain['id']}/sub-owners", json={"owner": person("owner")})
    assert r.status_code == 409 and r.json()["error"]["code"] == "USERNAME_RESERVED"
    # an outlet of another chain
    r = await admin.post(f"{ADMIN}/chains/{chain['id']}/sub-owners", json={
        "owner": person("thief"), "restaurant_ids": [str(world.restaurants["A"])]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "NOT_IN_CHAIN"
    # a sub-owner of another chain
    r = await admin.put(f"{ADMIN}/chains/{world.group_id}/scopes", json={"assignments": [
        {"outlet_id": str(world.restaurants["A"]), "sub_owner_id": chain["subs"]["west"]}]})
    assert r.status_code == 404


@pytest.mark.parametrize("role", ["owner", "manager"])
async def test_only_the_super_admin_allocates(chain, login, role):
    c = await login("A", role)
    base = f"{ADMIN}/chains/{chain['id']}"
    assert (await c.get(f"{base}/ownership")).status_code == 403
    assert (await c.post(f"{base}/sub-owners", json={"owner": person("x1y")})).status_code == 403
    assert (await c.put(f"{base}/scopes", json={"assignments": [
        {"outlet_id": chain["ids"]["n-1"], "sub_owner_id": None}]})).status_code == 403


async def test_database_refuses_cross_chain_and_double_scopes(chain, world):
    west = chain["subs"]["west"]
    r = await chain["admin"].post(f"{ADMIN}/chains/{world.group_id}/outlets", json={"name": "G Three", "slug": "g-3"})
    assert r.status_code in (200, 201), r.text
    (g3,), = _db("SELECT id FROM restaurants WHERE slug = 'g-3'")
    with psycopg.connect(SYNC_DSN, autocommit=True) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):  # outlet of chain G, sub-owner of Nation Foods
            conn.execute("INSERT INTO outlet_scopes (restaurant_id, group_id, sub_owner_id) VALUES (%s, %s, %s)",
                         (g3, chain["id"], west))
        with pytest.raises(psycopg.errors.UniqueViolation):  # n-1 already answers to south
            conn.execute("INSERT INTO outlet_scopes (restaurant_id, group_id, sub_owner_id) VALUES (%s, %s, %s)",
                         (chain["ids"]["n-1"], chain["id"], west))
        with pytest.raises(psycopg.errors.ForeignKeyViolation):  # moving a scoped outlet out without detaching
            conn.execute("UPDATE restaurants SET group_id = %s WHERE id = %s", (world.group_id, chain["ids"]["n-1"]))


async def test_relink_keeps_the_previous_owner_as_sub_owner(chain, login):
    admin = chain["admin"]
    r = await admin.post(f"{ADMIN}/independents", json={"name": "Solo Cafe", "slug": "solo-cafe",
                                                         "owner": person("soloowner")})
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    r = await admin.post(f"{ADMIN}/chains/{chain['id']}/relink", json={"restaurant_id": rid})
    assert r.status_code == 200, r.text
    own = (await admin.get(f"{ADMIN}/chains/{chain['id']}/ownership")).json()
    solo = next(s for s in own["sub_owners"] if s["username"] == "soloowner")
    assert solo["region"] == "Solo Cafe" and solo["restaurant_ids"] == [rid]
    c, code = await _as("solo-cafe", "soloowner")
    assert code == 200 and (await c.get(OWNER)).json()["role"] == "sub_owner"
    await c.aclose()
    c, code = await _as("solo-cafe", "boss")  # and the master gets it too
    assert code == 200
    await c.aclose()


async def test_merge_keeps_source_sub_owners_and_makes_source_master_a_sub_owner(chain, login):
    admin = chain["admin"]
    r = await admin.post(f"{ADMIN}/chains", json={
        "name": "Target Co", "outlets": [{"name": "T One", "slug": "t-1"}]})
    master("tboss", r.json())
    target = r.json()["id"]
    r = await admin.post(f"{ADMIN}/chains/{target}/merge", json={"source_chain_id": chain["id"]})
    assert r.status_code == 200, r.text
    own = (await admin.get(f"{ADMIN}/chains/{target}/ownership")).json()
    by = {s["username"]: s for s in own["sub_owners"]}
    assert len(by["south"]["restaurant_ids"]) == 2 and len(by["west"]["restaurant_ids"]) == 1
    assert "Boss" not in {s["name"] for s in own["sub_owners"]}  # every moved outlet had a sub-owner: the old
    # master has nothing left to own
    for slug, user, ok in (("n-1", "south", 200), ("n-1", "tboss", 200), ("n-1", "boss", 401)):
        c, code = await _as(slug, user)
        assert code == ok, (slug, user)
        await c.aclose()


async def test_purge_removes_sub_owners_and_scopes(chain):
    admin = chain["admin"]
    assert (await admin.patch(f"{ADMIN}/groups/{chain['id']}", json={"active": False})).status_code == 200
    await admin.get(f"{ADMIN}/chains/{chain['id']}/export.zip")
    r = await admin.post(f"{ADMIN}/chains/{chain['id']}/purge", json={"confirm": "Nation Foods"})
    assert r.status_code == 200, r.text
    assert _db("SELECT count(*) FROM chain_sub_owners WHERE group_id = %s", chain["id"]) == [(0,)]
    assert _db("SELECT count(*) FROM outlet_scopes WHERE group_id = %s", chain["id"]) == [(0,)]
    assert _db("SELECT count(*) FROM users WHERE name IN ('South', 'West', 'Boss')") == [(0,)]
