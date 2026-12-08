import pytest

from tests.conftest import PASSWORD

ADMIN = "/api/v1/admin"
ME = "/api/v1/auth/me"


def restaurant_body(**kw):
    body = {
        "name": "Dosa Corner",
        "slug": "dosa-corner",
        "owner": {"name": "Anita", "username": "anita", "password": "owner-pass-1", "email": "anita@dosa.example.com"},
    }
    body.update(kw)
    return body


async def test_groups_crud(world, login):
    c = await login(None, "super_admin")
    r = await c.post(f"{ADMIN}/groups", json={"name": "Coastal Chain", "owner": {"username": "coast"}})
    assert r.status_code == 422  # credentials are never typed in
    r = await c.post(f"{ADMIN}/groups", json={"name": "Coastal Chain"})
    assert r.status_code == 201  # every chain has a master owner of record from the start, with generated access
    assert r.json()["master_credentials"]["login_id"] == "coastal_chain_master"
    gid = r.json()["id"]
    names = [g["name"] for g in (await c.get(f"{ADMIN}/groups")).json()]
    assert names == ["Coastal Chain", "Group G"]
    r = await c.patch(f"{ADMIN}/groups/{gid}", json={"name": "Coastal Group"})
    assert r.json()["name"] == "Coastal Group" and r.json()["active"] is True


async def test_create_restaurant_with_owner_who_can_log_in(world, login, anon):
    c = await login(None, "super_admin")
    r = await c.post(f"{ADMIN}/restaurants", json=restaurant_body())
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["slug"] == "dosa-corner" and body["group_name"] == "Dosa Corner"  # new single-outlet group
    assert [o["username"] for o in body["owners"]] == ["anita"]
    r = await anon.post(
        "/api/v1/auth/login", json={"identifier": "anita", "password": "owner-pass-1", "restaurant_slug": "dosa-corner"}
    )
    assert r.status_code == 200 and r.json()["role"] == "owner"


async def test_chain_outlets_never_get_an_owner_of_their_own(world, login):
    """Unified master owner: an outlet is added from the chain (it reports to the master), never with its own
    owner through the restaurant form."""
    c = await login(None, "super_admin")
    r = await c.post(f"{ADMIN}/restaurants", json=restaurant_body(group_id=str(world.group_id)))
    assert r.status_code == 409 and r.json()["error"]["code"] == "USE_CHAIN_OUTLETS"
    listed = (await c.get(f"{ADMIN}/restaurants", params={"group_id": str(world.group_id)})).json()
    assert {x["slug"] for x in listed} == {"rest-a", "rest-b"}


@pytest.mark.parametrize(
    "override, status, code",
    [
        ({"slug": "admin"}, 422, "SLUG_RESERVED"),
        ({"slug": "Bad Slug"}, 422, "VALIDATION_ERROR"),
        ({"slug": "rest-a"}, 409, "SLUG_TAKEN"),
        ({"owner": {"name": "X", "username": "xx1", "password": "owner-pass-1", "email": "owner@a.example.com"}},
         409, "EMAIL_TAKEN"),
        ({"group_id": "00000000-0000-0000-0000-000000000000"}, 404, "NOT_FOUND"),
    ],
)
async def test_create_restaurant_rejections(world, login, override, status, code):
    c = await login(None, "super_admin")
    r = await c.post(f"{ADMIN}/restaurants", json=restaurant_body(**override))
    assert r.status_code == status and r.json()["error"]["code"] == code
    # failed create leaves nothing behind (single transaction)
    slugs = {x["slug"] for x in (await c.get(f"{ADMIN}/restaurants")).json()}
    assert "dosa-corner" not in slugs


async def test_restaurant_detail_and_edit(world, login):
    c = await login(None, "super_admin")
    rid = world.restaurants["A"]
    r = await c.get(f"{ADMIN}/restaurants/{rid}")
    assert r.status_code == 200 and r.json()["owners"][0]["username"] == "owner"
    r = await c.patch(f"{ADMIN}/restaurants/{rid}", json={"phone": "080-1234", "address": "MG Road"})
    assert r.json()["phone"] == "080-1234" and r.json()["address"] == "MG Road"


async def test_force_stop_restaurant_is_instant_and_scoped(world, login, anon):
    admin = await login(None, "super_admin")
    a_staff = await login("A", "manager")
    b_staff = await login("B", "manager")
    rid = world.restaurants["A"]

    r = await admin.patch(f"{ADMIN}/restaurants/{rid}", json={"active": False, "reason": "Subscription unpaid"})
    assert r.status_code == 200
    assert r.json()["active"] is False
    assert r.json()["status_reason"] == "Subscription unpaid" and r.json()["status_changed_at"]

    r = await a_staff.get(ME)  # existing session, very next request
    assert r.status_code == 403 and r.json()["error"]["code"] == "RESTAURANT_SUSPENDED"
    login_body = {"identifier": "waiter", "password": PASSWORD, "restaurant_slug": "rest-a"}
    assert (await anon.post("/api/v1/auth/login", json=login_body)).status_code == 401
    assert (await b_staff.get(ME)).status_code == 200  # other restaurant unaffected

    await admin.patch(f"{ADMIN}/restaurants/{rid}", json={"active": True})
    assert (await a_staff.get(ME)).status_code == 200
    assert (await anon.post("/api/v1/auth/login", json=login_body)).status_code == 200


async def test_force_stop_chain_stops_every_restaurant(world, login):
    admin = await login(None, "super_admin")
    clients = [await login("A", "owner"), await login("B", "waiter")]
    r = await admin.patch(f"{ADMIN}/groups/{world.group_id}", json={"active": False, "reason": "Chain suspended"})
    assert r.status_code == 200 and r.json()["status_reason"] == "Chain suspended"
    for c in clients:
        assert (await c.get(ME)).json()["error"]["code"] == "RESTAURANT_SUSPENDED"
    listed = (await admin.get(f"{ADMIN}/restaurants")).json()
    assert all(x["group_active"] is False for x in listed)
    assert (await admin.get(ME)).status_code == 200  # super admin is never locked out

    await admin.patch(f"{ADMIN}/groups/{world.group_id}", json={"active": True})
    for c in clients:
        assert (await c.get(ME)).status_code == 200


async def test_reset_owner_password(world, login, anon):
    owner_session = await login("A", "owner")
    admin = await login(None, "super_admin")
    rid = world.restaurants["A"]
    r = await admin.post(f"{ADMIN}/restaurants/{rid}/owner/reset-password",
                         json={"password": "admin-set-1", "user_id": str(world.users[("A", "owner")])})
    assert r.status_code == 204
    assert (await owner_session.get(ME)).status_code == 401
    r = await anon.post(
        "/api/v1/auth/login", json={"identifier": "owner", "password": "admin-set-1", "restaurant_slug": "rest-a"}
    )
    assert r.status_code == 200


async def test_reset_owner_password_with_two_owners_needs_user_id(world, login):
    # A chain outlet has two owners: the chain's master and the outlet's sub-owner.
    admin = await login(None, "super_admin")
    url = f"{ADMIN}/restaurants/{world.restaurants['A']}/owner/reset-password"
    r = await admin.post(url, json={"password": "admin-set-1"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "OWNER_REQUIRED"
    r = await admin.post(url, json={"password": "admin-set-1", "user_id": str(world.users[("A", "owner")])})
    assert r.status_code == 204


async def test_unknown_restaurant_and_group(world, login):
    admin = await login(None, "super_admin")
    zero = "00000000-0000-0000-0000-000000000000"
    assert (await admin.get(f"{ADMIN}/restaurants/{zero}")).status_code == 404
    assert (await admin.patch(f"{ADMIN}/groups/{zero}", json={"active": False})).status_code == 404


# ---------- blueprint v2 §4.3: subscription record + audit log ----------

async def test_force_stop_and_activate_are_audited_with_reason(world, login):
    c = await login(None, "super_admin")
    rid = world.restaurants["A"]
    await c.patch(f"/api/v1/admin/restaurants/{rid}", json={"active": False, "reason": "Unpaid November"})
    await c.patch(f"/api/v1/admin/restaurants/{rid}", json={"active": True})
    await c.patch(f"/api/v1/admin/groups/{world.group_id}", json={"active": False, "reason": "Chain paused"})
    rows = (await c.get("/api/v1/admin/audit")).json()
    assert [(r["action"], r["entity"]) for r in rows] == [
        ("force_stop", "group"), ("activate", "restaurant"), ("force_stop", "restaurant")
    ]
    assert rows[2]["detail"]["reason"] == "Unpaid November" and rows[2]["restaurant_id"] == str(rid)
    assert all(r["actor_id"] == str(world.super_admin_id) for r in rows)
    only_a = (await c.get("/api/v1/admin/audit", params={"restaurant_id": str(rid)})).json()
    assert len(only_a) == 2


async def test_subscription_record_is_stored_but_never_auto_stops(world, login):
    """Decision 6: record plan and paid-until; stopping stays a manual super admin action."""
    c = await login(None, "super_admin")
    rid = world.restaurants["A"]
    body = {"subscription_plan": "basic", "paid_until": "2020-01-31", "subscription_note": "Paid by UPI"}
    r = await c.patch(f"/api/v1/admin/restaurants/{rid}", json=body)
    assert r.status_code == 200
    assert r.json()["subscription_plan"] == "basic" and r.json()["paid_until"] == "2020-01-31"
    assert r.json()["active"] is True
    staff = await login("A", "waiter")  # paid_until in the past, still works
    assert (await staff.get("/api/v1/auth/me")).status_code == 200
    rows = (await c.get("/api/v1/admin/audit")).json()
    assert rows[0]["action"] == "subscription_update" and rows[0]["detail"]["subscription_plan"] == "basic"
    assert (await c.patch(f"/api/v1/admin/restaurants/{rid}", json={"paid_until": "not-a-date"})).status_code == 422
