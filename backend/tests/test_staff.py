import pytest

from tests.conftest import PASSWORD

STAFF = "/api/v1/staff"


def new_staff(**kw):
    body = {"name": "New Person", "username": "newbie", "password": "secret-pass-1", "role": "waiter"}
    body.update(kw)
    return body


async def test_list_staff_only_own_restaurant(world, login):
    c = await login("A", "manager")
    r = await c.get(STAFF)
    assert r.status_code == 200
    ids = {s["user_id"] for s in r.json()}
    assert ids == {str(world.users[("A", role)]) for role in ("waiter", "kitchen", "cashier", "manager", "owner")} | {
        str(world.master_id)}  # the chain's master owner holds access to every outlet
    assert r.json()[0]["role"] == "owner"  # owners first


async def test_manager_creates_waiter_who_can_log_in(world, login, anon):
    c = await login("A", "manager")
    r = await c.post(STAFF, json=new_staff(phone="91234 56789"))
    assert r.status_code == 201, r.text
    assert r.json()["phone"] == "9123456789" and r.json()["on_duty"] is False
    r = await anon.post(
        "/api/v1/auth/login", json={"identifier": "newbie", "password": "secret-pass-1", "restaurant_slug": "rest-a"}
    )
    assert r.status_code == 200 and r.json()["role"] == "waiter"


@pytest.mark.parametrize("role", ["manager", "owner"])
async def test_manager_cannot_create_senior_roles(world, login, role):
    c = await login("A", "manager")
    r = await c.post(STAFF, json=new_staff(role=role))
    assert r.status_code == 403


async def test_owner_can_create_manager(world, login):
    c = await login("A", "owner")
    assert (await c.post(STAFF, json=new_staff(role="manager"))).status_code == 201


async def test_manager_cannot_edit_or_reset_owner(world, login):
    c = await login("A", "manager")
    owner_id = world.users[("A", "owner")]
    assert (await c.patch(f"{STAFF}/{owner_id}", json={"name": "x"})).status_code == 403
    assert (await c.post(f"{STAFF}/{owner_id}/reset-password", json={"password": "hijacked-1"})).status_code == 403


async def test_manager_cannot_promote_waiter_to_manager(world, login):
    c = await login("A", "manager")
    r = await c.patch(f"{STAFF}/{world.users[('A', 'waiter')]}", json={"role": "manager"})
    assert r.status_code == 403


async def test_owner_cannot_change_own_role_or_deactivate_self(world, login):
    c = await login("A", "owner")
    me = world.users[("A", "owner")]
    r = await c.patch(f"{STAFF}/{me}", json={"role": "waiter"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "CANNOT_CHANGE_OWN_ROLE"
    r = await c.patch(f"{STAFF}/{me}", json={"active": False})
    assert r.status_code == 400 and r.json()["error"]["code"] == "CANNOT_DEACTIVATE_SELF"


async def test_duplicate_username_and_phone(world, login):
    c = await login("A", "manager")
    r = await c.post(STAFF, json=new_staff(username="waiter"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "USERNAME_TAKEN"
    r = await c.post(STAFF, json=new_staff(phone=world.phones[("A", "kitchen")]))
    assert r.status_code == 409 and r.json()["error"]["code"] == "PHONE_TAKEN"


async def test_same_username_allowed_in_other_restaurant(world, login):
    c = await login("B", "manager")
    assert (await c.post(STAFF, json=new_staff())).status_code == 201
    c = await login("A", "manager")
    assert (await c.post(STAFF, json=new_staff())).status_code == 201


async def test_invalid_phone_and_unknown_fields(world, login):
    c = await login("A", "manager")
    r = await c.post(STAFF, json=new_staff(phone="12345"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_PHONE"
    r = await c.post(STAFF, json=new_staff(is_super_admin=True))
    assert r.status_code == 422


async def test_edit_name_and_phone(world, login):
    c = await login("A", "manager")
    uid = world.users[("A", "kitchen")]
    r = await c.patch(f"{STAFF}/{uid}", json={"name": "Chef Ravi", "phone": "9876543210"})
    assert r.status_code == 200
    assert r.json()["name"] == "Chef Ravi" and r.json()["phone"] == "9876543210"
    assert (await c.get(f"{STAFF}/{uid}")).json()["name"] == "Chef Ravi"


async def test_duty_toggle_and_filter(world, login):
    c = await login("A", "manager")
    waiter = world.users[("A", "waiter")]
    r = await c.patch(f"{STAFF}/{waiter}/duty", json={"on_duty": True})
    assert r.status_code == 200
    assert r.json()["on_duty"] is True and r.json()["on_duty_changed_at"] is not None
    on_floor = (await c.get(STAFF, params={"on_duty": "true"})).json()
    assert [s["user_id"] for s in on_floor] == [str(waiter)]
    off = (await c.get(STAFF, params={"on_duty": "false"})).json()
    assert str(waiter) not in {s["user_id"] for s in off}
    r = await c.patch(f"{STAFF}/{waiter}/duty", json={"on_duty": False})
    assert r.json()["on_duty"] is False


async def test_duty_requires_strict_bool(world, login):
    c = await login("A", "manager")
    r = await c.patch(f"{STAFF}/{world.users[('A', 'waiter')]}/duty", json={"on_duty": "yes"})
    assert r.status_code == 422


@pytest.mark.parametrize("role", ["waiter", "kitchen", "cashier"])
async def test_floor_staff_cannot_toggle_duty(world, login, role):
    c = await login("A", role)
    r = await c.patch(f"{STAFF}/{world.users[('A', 'waiter')]}/duty", json={"on_duty": True})
    assert r.status_code == 403


async def test_deactivate_takes_offline_drops_session_and_blocks_duty(world, login):
    waiter_client = await login("A", "waiter")
    c = await login("A", "manager")
    uid = world.users[("A", "waiter")]
    await c.patch(f"{STAFF}/{uid}/duty", json={"on_duty": True})
    r = await c.patch(f"{STAFF}/{uid}", json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False and r.json()["on_duty"] is False
    assert (await waiter_client.get("/api/v1/auth/me")).status_code == 401
    r = await c.patch(f"{STAFF}/{uid}/duty", json={"on_duty": True})
    assert r.status_code == 400 and r.json()["error"]["code"] == "STAFF_INACTIVE"


async def test_reset_password(world, login, anon):
    c = await login("A", "manager")
    uid = world.users[("A", "cashier")]
    assert (await c.post(f"{STAFF}/{uid}/reset-password", json={"password": "fresh-pass-1"})).status_code == 204
    body = {"identifier": "cashier", "restaurant_slug": "rest-a"}
    assert (await anon.post("/api/v1/auth/login", json={**body, "password": PASSWORD})).status_code == 401
    assert (await anon.post("/api/v1/auth/login", json={**body, "password": "fresh-pass-1"})).status_code == 200


async def test_unknown_and_malformed_ids(world, login):
    c = await login("A", "manager")
    assert (await c.get(f"{STAFF}/00000000-0000-0000-0000-000000000000")).status_code == 404
    assert (await c.get(f"{STAFF}/not-a-uuid")).status_code == 422


@pytest.mark.parametrize("role", ["waiter", "kitchen", "cashier", "manager", "owner"])
async def test_staff_toggle_their_own_online_status(world, login, role):
    """Blueprint §2 Waiter: staff start and end their own shift."""
    c = await login("A", role)
    assert (await c.get("/api/v1/auth/me")).json()["on_duty"] is False
    r = await c.patch(f"{STAFF}/me/duty", json={"on_duty": True})
    assert r.status_code == 200
    assert r.json()["user_id"] == str(world.users[("A", role)]) and r.json()["on_duty"] is True
    assert (await c.get("/api/v1/auth/me")).json()["on_duty"] is True
    manager = await login("A", "manager")
    on_floor = {s["user_id"] for s in (await manager.get(STAFF, params={"on_duty": "true"})).json()}
    assert on_floor == {str(world.users[("A", role)])}  # only themselves, nobody in B
    r = await c.patch(f"{STAFF}/me/duty", json={"on_duty": False})
    assert r.json()["on_duty"] is False


async def test_own_toggle_does_not_touch_same_username_in_other_restaurant(world, login):
    await (await login("A", "waiter")).patch(f"{STAFF}/me/duty", json={"on_duty": True})
    b_manager = await login("B", "manager")
    assert (await b_manager.get(STAFF, params={"on_duty": "true"})).json() == []


async def test_super_admin_has_no_shift(world, login):
    c = await login(None, "super_admin")
    assert (await c.patch(f"{STAFF}/me/duty", json={"on_duty": True})).status_code == 403
    assert (await c.get("/api/v1/auth/me")).json()["on_duty"] is None


# ---------- blueprint v2: §3.2 who creates whom, §3.3 matrix, §5.1 shifts + audit ----------

@pytest.mark.parametrize("role", ["waiter", "kitchen", "cashier"])
async def test_owner_manages_floor_staff_but_not_other_owners(world, login, role):
    c = await login("A", "owner")
    uid = world.users[("A", role)]
    assert (await c.post(STAFF, json=new_staff(role=role))).status_code == 201
    assert (await c.patch(f"{STAFF}/{uid}", json={"name": "Edited"})).json()["name"] == "Edited"
    assert (await c.patch(f"{STAFF}/{uid}/duty", json={"on_duty": True})).json()["on_duty"] is True
    assert (await c.post(f"{STAFF}/{uid}/reset-password", json={"password": "owner-set-1"})).status_code == 204
    assert (await c.post(STAFF, json=new_staff(username="own2", role="owner"))).status_code == 403


async def test_owner_manages_managers(world, login, anon):
    c = await login("A", "owner")
    mid = world.users[("A", "manager")]
    r = await c.patch(f"{STAFF}/{mid}", json={"name": "Floor Boss"})
    assert r.status_code == 200 and r.json()["name"] == "Floor Boss"
    assert (await c.post(f"{STAFF}/{mid}/reset-password", json={"password": "boss-pass-1"})).status_code == 204
    body = {"identifier": "manager", "restaurant_slug": "rest-a", "password": "boss-pass-1"}
    assert (await anon.post("/api/v1/auth/login", json=body)).status_code == 200
    assert (await c.patch(f"{STAFF}/{mid}", json={"active": False})).status_code == 200


async def test_manager_cannot_toggle_another_managers_shift(world, login):
    owner = await login("A", "owner")
    other = (await owner.post(STAFF, json=new_staff(username="mgr2", role="manager"))).json()["user_id"]
    c = await login("A", "manager")
    assert (await c.patch(f"{STAFF}/{other}/duty", json={"on_duty": True})).status_code == 403


async def test_shift_history_records_every_change(world, login):
    c = await login("A", "manager")
    waiter = world.users[("A", "waiter")]
    await c.patch(f"{STAFF}/{waiter}/duty", json={"on_duty": True})
    await c.patch(f"{STAFF}/{waiter}/duty", json={"on_duty": True})  # no change -> no row
    w = await login("A", "waiter")
    await w.patch(f"{STAFF}/me/duty", json={"on_duty": False})
    rows = (await c.get(f"{STAFF}/shifts", params={"user_id": str(waiter)})).json()
    assert [r["status"] for r in rows] == ["offline", "online"]
    assert rows[0]["changed_by"] == str(waiter) and rows[1]["changed_by"] == str(world.users[("A", "manager")])
    # B sees none of it
    b = await login("B", "manager")
    assert (await b.get(f"{STAFF}/shifts")).json() == []


async def test_deactivating_online_staff_logs_offline(world, login):
    c = await login("A", "manager")
    waiter = world.users[("A", "waiter")]
    await c.patch(f"{STAFF}/{waiter}/duty", json={"on_duty": True})
    await c.patch(f"{STAFF}/{waiter}", json={"active": False})
    rows = (await c.get(f"{STAFF}/shifts")).json()
    assert rows[0]["status"] == "offline" and rows[0]["user_id"] == str(waiter)


async def test_last_login_and_created_by(world, login):
    c = await login("A", "manager")
    me = (await c.get(f"{STAFF}/{world.users[('A', 'manager')]}")).json()
    assert me["last_login_at"] is not None
    new = (await c.post(STAFF, json=new_staff())).json()
    assert new["last_login_at"] is None


async def test_staff_changes_are_audited(world, login):
    c = await login("A", "manager")
    uid = (await c.post(STAFF, json=new_staff())).json()["user_id"]
    await c.patch(f"{STAFF}/{uid}", json={"role": "kitchen"})
    await c.post(f"{STAFF}/{uid}/reset-password", json={"password": "another-pass-1"})
    await c.patch(f"{STAFF}/{uid}", json={"active": False})
    admin = await login(None, "super_admin")
    rows = (await admin.get("/api/v1/admin/audit", params={"restaurant_id": str(world.restaurants["A"])})).json()
    actions = [r["action"] for r in rows if r["entity_id"] == uid]
    assert actions == ["staff.deactivate", "staff.reset_password", "staff.role_change", "staff.create"]
    assert all(r["actor_id"] == str(world.users[("A", "manager")]) for r in rows if r["entity_id"] == uid)
