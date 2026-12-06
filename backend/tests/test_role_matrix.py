"""Every endpoint x every role. Expected status per role; anything not listed must be 403."""
import pytest

from tests.conftest import ROLES

ALL = ["anonymous", *ROLES, "super_admin"]


def staff_body(role):
    return {"name": "Matrix", "username": f"m-{role}", "password": "matrix-pass-1", "role": "waiter"}


# (method, path template, body factory, {role: expected status}); missing roles -> 403, anonymous -> 401
MATRIX = [
    ("GET", "/api/v1/auth/me", None, {r: 200 for r in [*ROLES, "super_admin"]}),
    ("GET", "/api/v1/staff", None, {"owner": 200, "manager": 200}),
    ("PATCH", "/api/v1/staff/me/duty", lambda r: {"on_duty": True}, {r: 200 for r in ROLES}),
    ("POST", "/api/v1/staff", staff_body, {"owner": 201, "manager": 201}),
    ("GET", "/api/v1/staff/{waiter}", None, {"owner": 200, "manager": 200}),
    ("PATCH", "/api/v1/staff/{waiter}", lambda r: {"name": "Renamed"}, {"owner": 200, "manager": 200}),
    ("PATCH", "/api/v1/staff/{waiter}/duty", lambda r: {"on_duty": True}, {"owner": 200, "manager": 200}),
    ("POST", "/api/v1/staff/{waiter}/reset-password", lambda r: {"password": "matrix-pass-1"},
     {"owner": 204, "manager": 204}),
    ("GET", "/api/v1/admin/groups", None, {"super_admin": 200}),
    ("POST", "/api/v1/admin/groups", lambda r: {"name": "G2"}, {"super_admin": 201}),
    ("PATCH", "/api/v1/admin/groups/{group}", lambda r: {"name": "G renamed"}, {"super_admin": 200}),
    ("GET", "/api/v1/admin/restaurants", None, {"super_admin": 200}),
    ("GET", "/api/v1/admin/restaurants/{rest}", None, {"super_admin": 200}),
    ("PATCH", "/api/v1/admin/restaurants/{rest}", lambda r: {"address": "x"}, {"super_admin": 200}),
    ("POST", "/api/v1/admin/restaurants", lambda r: {
        "name": "M", "slug": "matrix-place",
        "owner": {"name": "O", "username": "own", "password": "matrix-pass-1"}}, {"super_admin": 201}),
    ("POST", "/api/v1/admin/restaurants/{rest}/owner/reset-password", lambda r: {"password": "matrix-pass-1"},
     {"super_admin": 204}),
]

CASES = [(m, p, b, exp, role) for (m, p, b, exp) in MATRIX for role in ALL]


@pytest.mark.parametrize(
    "method, path, body, expected, role", CASES, ids=[f"{c[0]} {c[1]} [{c[4]}]" for c in CASES]
)
async def test_role_matrix(world, login, anon, method, path, body, expected, role):
    url = path.format(waiter=world.users[("A", "waiter")], group=world.group_id, rest=world.restaurants["A"])
    if role == "anonymous":
        client, want = anon, 401
    else:
        client = await login(None if role == "super_admin" else "A", role)
        want = expected.get(role, 403)
    kwargs = {"json": body(role)} if body else {}
    r = await client.request(method, url, **kwargs)
    assert r.status_code == want, r.text
    if want in (401, 403):
        assert r.json()["error"]["code"] in ("UNAUTHENTICATED", "FORBIDDEN")
