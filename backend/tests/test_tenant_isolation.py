"""Hard rule 1: restaurant A can never read or change restaurant B's data.

Isolation is enforced in the services (every query filters by the caller's restaurant_id), so these
HTTP-level tests are the safety net: every tenant endpoint added later gets a case here."""

from tests.conftest import ROLES


async def test_every_staff_endpoint_with_b_ids_returns_404(world, login):
    c = await login("A", "owner")
    for role in ROLES:
        uid = world.users[("B", role)]
        calls = [
            c.get(f"/api/v1/staff/{uid}"),
            c.patch(f"/api/v1/staff/{uid}", json={"name": "pwned", "active": False}),
            c.patch(f"/api/v1/staff/{uid}/duty", json={"on_duty": True}),
            c.post(f"/api/v1/staff/{uid}/reset-password", json={"password": "pwned-pass-1"}),
        ]
        for call in calls:
            r = await call
            assert r.status_code == 404, (role, r.text)
            assert str(uid) not in r.text

    listing = (await c.get("/api/v1/staff")).text
    for role in ROLES:
        assert str(world.users[("B", role)]) not in listing
    assert str(world.super_admin_id) not in listing

    # B is untouched
    b = await login("B", "owner")
    b_staff = (await b.get("/api/v1/staff")).json()
    assert all(s["name"] != "pwned" and s["active"] and not s["on_duty"] for s in b_staff)


async def test_tenant_cannot_use_admin_routes_on_b(world, login):
    c = await login("A", "owner")
    rid = world.restaurants["B"]
    for r in [
        await c.get(f"/api/v1/admin/restaurants/{rid}"),
        await c.patch(f"/api/v1/admin/restaurants/{rid}", json={"active": False}),
        await c.post(f"/api/v1/admin/restaurants/{rid}/owner/reset-password", json={"password": "pwned-pass-1"}),
        await c.patch(f"/api/v1/admin/groups/{world.group_id}", json={"active": False}),
    ]:
        assert r.status_code == 403
        assert str(rid) not in r.text


async def test_me_and_session_scoped_to_own_restaurant(world, login):
    """A user's session only ever resolves to the restaurant in their token."""
    c = await login("A", "manager")
    me = (await c.get("/api/v1/auth/me")).json()
    assert me["restaurant"]["id"] == str(world.restaurants["A"])
    assert str(world.restaurants["B"]) not in (await c.get("/api/v1/staff")).text


async def test_same_username_in_b_is_never_resolved_from_a(world, login):
    """Membership lookup must filter by restaurant: A's waiter and B's waiter share a username."""
    a = await login("A", "waiter")
    b = await login("B", "waiter")
    assert (await a.get("/api/v1/auth/me")).json()["user"]["id"] == str(world.users[("A", "waiter")])
    assert (await b.get("/api/v1/auth/me")).json()["user"]["id"] == str(world.users[("B", "waiter")])
