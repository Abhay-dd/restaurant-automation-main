"""Master owner credentials: the ID is derived from the chain name (`<chain>_master`), the username is always
`owner`, the password is generated, shown once and never stored in clear or audited."""
import re

import psycopg

from tests.conftest import SYNC_DSN

ADMIN = "/api/v1/admin"
LOGIN = "/api/v1/auth/login"


def _db(sql: str, *args):
    with psycopg.connect(SYNC_DSN, autocommit=True) as conn:
        cur = conn.execute(sql, args)
        return cur.fetchall() if cur.description else []


async def _chain(admin, name: str, slugs=("x-1", "x-2"), **extra) -> dict:
    r = await admin.post(f"{ADMIN}/chains", json={"name": name, **extra,
                                                  "outlets": [{"name": s.upper(), "slug": s} for s in slugs]})
    assert r.status_code == 201, r.text
    return r.json()


async def test_credentials_are_derived_and_generated(world, login, anon):
    admin = await login(None, "super_admin")
    c = await _chain(admin, "  Spice & Co. (South)!  ")
    creds = c["master_credentials"]
    assert creds["login_id"] == "spice_co_south_master" and creds["username"] == "owner"
    pw = creds["password"]
    assert re.fullmatch(r"[A-Za-z0-9]{14}", pw) and re.search(r"[a-z]", pw) and re.search(r"[A-Z]", pw) \
        and re.search(r"\d", pw)
    assert c["owner_name"] == "Spice & Co. (South)! master owner"
    # the master holds `owner` at every outlet, and nothing else about the person is in the credential
    rows = _db("SELECT r.slug, m.username FROM memberships m JOIN restaurants r ON r.id = m.restaurant_id "
               "JOIN users u ON u.id = m.user_id WHERE u.login_id = %s ORDER BY 1", creds["login_id"])
    assert rows == [("x-1", "owner"), ("x-2", "owner")]
    assert _db("SELECT email, phone FROM users WHERE login_id = %s", creds["login_id"]) == [(None, None)]
    # shown once: never in later reads, never stored in clear, never audited
    detail = (await admin.get(f"{ADMIN}/chains/{c['id']}")).json()
    own = (await admin.get(f"{ADMIN}/chains/{c['id']}/ownership")).json()
    assert "master_credentials" not in detail or detail["master_credentials"] is None
    assert pw not in str(detail) + str(own) and own["master"]["login_id"] == "spice_co_south_master"
    assert _db("SELECT count(*) FROM users WHERE password_hash LIKE %s", f"%{pw}%") == [(0,)]
    assert _db("SELECT count(*) FROM audit_log WHERE detail::text LIKE %s", f"%{pw}%") == [(0,)]

    # sign in: master ID alone, master ID at an outlet, or `owner` at an outlet
    r = await anon.post(LOGIN, json={"identifier": creds["login_id"], "password": pw})
    assert r.status_code == 200 and r.json()["role"] == "owner"
    r = await anon.post(LOGIN, json={"identifier": creds["login_id"].upper(), "password": pw, "restaurant_slug": "x-2"})
    assert r.status_code == 200 and r.json()["restaurant"]["slug"] == "x-2"
    r = await anon.post(LOGIN, json={"identifier": "owner", "password": pw, "restaurant_slug": "x-1"})
    assert r.status_code == 200
    r = await anon.post(LOGIN, json={"identifier": creds["login_id"], "password": "wrong-password"})
    assert r.status_code == 401


async def test_typed_credentials_are_refused(world, login):
    admin = await login(None, "super_admin")
    for owner in ({"name": "X", "username": "boss"}, {"password": "password123"}, {"email": "x@example.com"}):
        r = await admin.post(f"{ADMIN}/chains", json={"name": "Typed", "owner": owner})
        assert r.status_code == 422, owner


async def test_same_name_gets_a_distinct_id(world, login):
    admin = await login(None, "super_admin")
    a = await _chain(admin, "Twin Foods", ("t-1",))
    b = await _chain(admin, "twin foods", ("t-2",))
    assert a["master_credentials"]["login_id"] == "twin_foods_master"
    assert b["master_credentials"]["login_id"] == "twin_foods_master2"


async def test_reset_generates_a_new_password_and_ends_sessions(world, login, anon):
    admin = await login(None, "super_admin")
    c = await _chain(admin, "Reset Co", ("r-1",))
    old = c["master_credentials"]
    r = await anon.post(LOGIN, json={"identifier": old["login_id"], "password": old["password"]})
    assert r.status_code == 200
    assert (await anon.get("/api/v1/auth/me")).status_code == 200
    r = await admin.post(f"{ADMIN}/chains/{c['id']}/master/password")
    assert r.status_code == 200
    new = r.json()
    assert new["login_id"] == old["login_id"] and new["username"] == "owner" and new["password"] != old["password"]
    assert (await anon.get("/api/v1/auth/me")).status_code == 401  # open session signed out
    assert (await anon.post(LOGIN, json={"identifier": old["login_id"], "password": old["password"]})).status_code \
        == 401
    assert (await anon.post(LOGIN, json={"identifier": "owner", "password": new["password"],
                                         "restaurant_slug": "r-1"})).status_code == 200
    assert _db("SELECT count(*) FROM audit_log WHERE action = 'chain.master_password_reset'") == [(1,)]
    assert _db("SELECT count(*) FROM audit_log WHERE detail::text LIKE %s", f"%{new['password']}%") == [(0,)]


async def test_relinked_venue_owner_gives_up_owner_username(world, login, anon):
    """A venue's owner signed in as `owner`; after joining a chain that name is the master's, and the previous
    owner keeps working as the outlet's sub-owner under a name of their own."""
    admin = await login(None, "super_admin")
    r = await admin.post(f"{ADMIN}/independents", json={"name": "Old Mill", "slug": "old-mill", "owner": {
        "name": "Mill Keeper", "username": "owner", "password": "password123"}})
    assert r.status_code == 201, r.text
    venue = r.json()["id"]
    c = await _chain(admin, "Grain Group", ("g-1",))
    r = await admin.post(f"{ADMIN}/chains/{c['id']}/relink", json={"restaurant_id": venue})
    assert r.status_code == 200, r.text
    own = (await admin.get(f"{ADMIN}/chains/{c['id']}/ownership")).json()
    keeper = next(s for s in own["sub_owners"] if s["name"] == "Mill Keeper")
    assert keeper["username"] == "mill.keeper" and keeper["restaurant_ids"] == [venue]
    r = await anon.post(LOGIN, json={"identifier": "owner", "password": c["master_credentials"]["password"],
                                     "restaurant_slug": "old-mill"})
    assert r.status_code == 200 and r.json()["user"]["name"] == "Grain Group master owner"
    r = await anon.post(LOGIN, json={"identifier": "mill.keeper", "password": "password123",
                                     "restaurant_slug": "old-mill"})
    assert r.status_code == 200


async def test_master_view_is_isolated_from_independent_venues(world, login, anon):
    admin = await login(None, "super_admin")
    c = await _chain(admin, "Iso Chain", ("i-1",))
    await admin.post(f"{ADMIN}/independents", json={"name": "Lone Cafe", "slug": "lone-cafe", "owner": {
        "name": "Lone", "username": "lone", "password": "password123"}})
    creds = c["master_credentials"]
    r = await anon.post(LOGIN, json={"identifier": creds["login_id"], "password": creds["password"]})
    assert r.status_code == 200
    o = (await anon.get("/api/v1/dashboard/owner")).json()
    assert o["role"] == "master" and [x["name"] for x in o["locations"]] == ["I-1"]
    assert "Lone" not in str(o) and "Lone" not in str((await anon.get("/api/v1/auth/outlets")).json())
    r = await anon.post(LOGIN, json={"identifier": creds["login_id"], "password": creds["password"],
                                     "restaurant_slug": "lone-cafe"})
    assert r.status_code == 401


async def test_master_id_in_the_restaurant_code_box_also_works(world, login, anon):
    admin = await login(None, "super_admin")
    creds = (await _chain(admin, "Box Co", ("b-1",)))["master_credentials"]
    for ident in ("owner", "OWNER", creds["login_id"]):
        r = await anon.post(LOGIN, json={"identifier": ident, "password": creds["password"],
                                         "restaurant_slug": creds["login_id"]})
        assert r.status_code == 200 and r.json()["restaurant"]["slug"] == "b-1", ident
    for ident, pw in (("onwer", creds["password"]), ("owner", "wrong-password")):  # a typo or a wrong password
        r = await anon.post(LOGIN, json={"identifier": ident, "password": pw, "restaurant_slug": creds["login_id"]})
        assert r.status_code == 401
