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
    r = await c.post(f"{ADMIN}/groups", json={"name": "Coastal Chain"})
    assert r.status_code == 201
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


async def test_create_restaurant_in_existing_group(world, login):
    c = await login(None, "super_admin")
    r = await c.post(f"{ADMIN}/restaurants", json=restaurant_body(group_id=str(world.group_id)))
    assert r.json()["group_id"] == str(world.group_id)
    listed = (await c.get(f"{ADMIN}/restaurants", params={"group_id": str(world.group_id)})).json()
    assert {x["slug"] for x in listed} == {"rest-a", "rest-b", "dosa-corner"}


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
    r = await admin.post(f"{ADMIN}/restaurants/{rid}/owner/reset-password", json={"password": "admin-set-1"})
    assert r.status_code == 204
    assert (await owner_session.get(ME)).status_code == 401
    r = await anon.post(
        "/api/v1/auth/login", json={"identifier": "owner", "password": "admin-set-1", "restaurant_slug": "rest-a"}
    )
    assert r.status_code == 200


async def test_reset_owner_password_with_two_owners_needs_user_id(world, login):
    owner = await login("A", "owner")
    await owner.post(
        "/api/v1/staff", json={"name": "Co Owner", "username": "coowner", "password": "co-owner-1", "role": "owner"}
    )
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
