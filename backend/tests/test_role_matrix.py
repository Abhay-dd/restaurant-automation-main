"""Every endpoint x every role (blueprint §3.3 permission matrix). Missing roles must get 403."""
import uuid

import pytest

from tests.conftest import ROLES

ALL = ["anonymous", *ROLES, "super_admin"]
EVERY_STAFF = {r: 200 for r in ROLES}


def staff_body(role):
    return {"name": "Matrix", "username": f"m-{role}", "password": "matrix-pass-1", "role": "waiter"}


# (method, path template, body factory(ctx), {role: expected status}); missing roles -> 403, anonymous -> 401
MATRIX = [
    ("GET", "/api/v1/auth/me", None, {r: 200 for r in [*ROLES, "super_admin"]}),
    # staff: Owner manages Managers + floor staff, Manager manages floor staff (§3.2 + user decision)
    ("GET", "/api/v1/staff", None, {"owner": 200, "manager": 200}),
    ("GET", "/api/v1/staff/shifts", None, {"owner": 200, "manager": 200}),
    ("PATCH", "/api/v1/staff/me/duty", lambda c: {"on_duty": True}, EVERY_STAFF),
    ("POST", "/api/v1/staff", lambda c: staff_body("w"), {"owner": 201, "manager": 201}),
    ("POST", "/api/v1/staff", lambda c: {**staff_body("m"), "role": "manager"}, {"owner": 201}),
    ("GET", "/api/v1/staff/{waiter}", None, {"owner": 200, "manager": 200}),
    ("PATCH", "/api/v1/staff/{waiter}", lambda c: {"name": "Renamed"}, {"owner": 200, "manager": 200}),
    ("PATCH", "/api/v1/staff/{manager}", lambda c: {"name": "Renamed"}, {"owner": 200}),
    ("PATCH", "/api/v1/staff/{waiter}/duty", lambda c: {"on_duty": True}, {"owner": 200, "manager": 200}),
    ("POST", "/api/v1/staff/{waiter}/reset-password", lambda c: {"password": "matrix-pass-1"},
     {"owner": 204, "manager": 204}),
    ("POST", "/api/v1/staff/{manager}/reset-password", lambda c: {"password": "matrix-pass-1"}, {"owner": 204}),
    # menu: everyone reads, Manager edits, Manager + Kitchen mark sold out
    ("GET", "/api/v1/menu/categories", None, EVERY_STAFF),
    ("GET", "/api/v1/menu/dishes", None, EVERY_STAFF),
    ("POST", "/api/v1/menu/categories", lambda c: {"name": "Matrix"}, {"manager": 201}),
    ("PATCH", "/api/v1/menu/categories/{cat}", lambda c: {"name": "Renamed"}, {"manager": 200}),
    ("POST", "/api/v1/menu/dishes", lambda c: {"name": "Matrix", "category_id": c["cat"], "price": 10},
     {"manager": 201}),
    ("PATCH", "/api/v1/menu/dishes/{dish}", lambda c: {"price": "12.50"}, {"manager": 200}),
    ("PATCH", "/api/v1/menu/dishes/{dish}/availability", lambda c: {"available": False},
     {"manager": 200, "kitchen": 200}),
    ("POST", "/api/v1/menu/sample", None, {"manager": 200}),
    ("PUT", "/api/v1/menu/categories/order", lambda c: {"ids": [c["cat"]]}, {"manager": 200}),
    ("PUT", "/api/v1/menu/dishes/order", lambda c: {"category_id": c["cat"], "ids": [c["dish"]]}, {"manager": 200}),
    # a JSON body is not an image: the manager passes the role check and gets 422
    ("POST", "/api/v1/menu/images", lambda c: {"not": "an image"}, {"manager": 422}),
    # tables: everyone reads, Manager creates, edits and downloads QR
    ("GET", "/api/v1/tables", None, EVERY_STAFF),
    ("POST", "/api/v1/tables", lambda c: {"number": 50}, {"manager": 201}),
    ("POST", "/api/v1/tables/bulk", lambda c: {"count": 2}, {"manager": 201}),
    ("PATCH", "/api/v1/tables/{table}", lambda c: {"label": "Patio 1"}, {"manager": 200}),
    ("POST", "/api/v1/tables/{table}/regenerate-token", None, {"manager": 200}),
    ("GET", "/api/v1/tables/{table}/qr?format=svg", None, {"manager": 200}),
    # inventory: Manager writes; Owner + Kitchen read
    ("GET", "/api/v1/ingredients", None, {"manager": 200, "owner": 200, "kitchen": 200}),
    ("POST", "/api/v1/ingredients", lambda c: {"name": "Salt", "base_unit": "g"}, {"manager": 201}),
    ("POST", "/api/v1/stock/purchase", lambda c: {"ingredient_id": c["ing"], "quantity": 5}, {"manager": 200}),
    ("GET", "/api/v1/stock/movements", None, {"manager": 200, "owner": 200, "kitchen": 200}),
    ("GET", "/api/v1/recipes", None, {"manager": 200, "owner": 200, "kitchen": 200}),
    ("PUT", "/api/v1/recipes/{dish}", lambda c: {"lines": [{"ingredient_id": c["ing"], "quantity": 3}]},
     {"manager": 200}),
    # billing: Cashier + Manager bill; Owner reads; Manager + Owner void
    ("POST", "/api/v1/bills", lambda c: {"items": [{"dish_id": c["dish"], "quantity": 1}], "payment_mode": "cash",
                                         "idempotency_key": "matrix-key-1"}, {"cashier": 201, "manager": 201}),
    ("GET", "/api/v1/bills", None, {"cashier": 200, "manager": 200, "owner": 200}),
    ("GET", "/api/v1/bills/summary", None, {"cashier": 200, "manager": 200, "owner": 200}),
    ("POST", "/api/v1/bills/{bill}/void", lambda c: {"reason": "matrix"}, {"manager": 200, "owner": 200}),
    # finance + CRM: Owner and Manager
    ("GET", "/api/v1/expenses", None, {"owner": 200, "manager": 200}),
    ("POST", "/api/v1/expenses", lambda c: {"category": "water", "amount": 5, "expense_date": "2026-12-01"},
     {"owner": 201, "manager": 201}),
    ("GET", "/api/v1/customers", None, {"owner": 200, "manager": 200}),
    ("GET", "/api/v1/dashboard/summary", None, {"owner": 200, "manager": 200}),
    ("GET", "/api/v1/dashboard/hub", None, {"owner": 200, "manager": 200}),
    ("GET", "/api/v1/dashboard/owner", None, {"owner": 200}),
    # orders + kitchen
    ("POST", "/api/v1/orders", lambda c: {"table_id": c["table"], "idempotency_key": "matrix-order",
                                          "items": [{"dish_id": c["dish"], "quantity": 1}]},
     {"waiter": 201, "manager": 201}),
    ("GET", "/api/v1/orders/active", None, EVERY_STAFF),
    ("GET", "/api/v1/orders/ready-feed", None, {"waiter": 200, "manager": 200}),
    ("GET", "/api/v1/orders/open-tables", None, {"cashier": 200, "manager": 200, "owner": 200}),
    ("GET", "/api/v1/orders/table/{table}", None, {"cashier": 200, "manager": 200, "owner": 200}),
    ("PATCH", "/api/v1/orders/{order}/status", lambda c: {"status": "cooking"}, {"kitchen": 200, "manager": 200}),
    ("PATCH", "/api/v1/orders/{order}/status", lambda c: {"status": "cancelled", "reason": "matrix"},
     {"waiter": 200, "manager": 200}),
    ("POST", "/api/v1/bills/{bill}/send-whatsapp", None, {"cashier": 422, "manager": 422, "owner": 422}),
    # WhatsApp routing: bill feed -> cashier interface; directives -> manager sends, every staff reads own inbox
    ("GET", "/api/v1/bills/whatsapp-feed", None, {"cashier": 200, "manager": 200}),
    ("POST", "/api/v1/directives/preview", lambda c: {"message": "hi", "target_roles": ["waiter"]}, {"manager": 200}),
    ("POST", "/api/v1/directives", lambda c: {"message": "hi", "target_roles": ["waiter"], "send_whatsapp": False},
     {"manager": 201}),
    ("GET", "/api/v1/directives", None, {"manager": 200}),
    ("GET", "/api/v1/whatsapp/config", None, {"manager": 200, "owner": 200}),
    ("GET", "/api/v1/whatsapp/rules", None, {"manager": 200}),
    ("GET", "/api/v1/crm/engagement", None, {"manager": 200, "owner": 200}),
    ("GET", "/api/v1/crm/loyalty", None, {"manager": 200, "owner": 200}),
    ("GET", "/api/v1/crm/hygiene", None, {"manager": 200}),
    ("POST", "/api/v1/crm/hygiene/sweep", None, {"manager": 200}),
    ("POST", "/api/v1/crm/hygiene/purge", lambda c: {"customer_ids": []}, {"manager": 200}),
    ("POST", "/api/v1/whatsapp/rules", lambda c: {"name": f"Rule {uuid.uuid4().hex[:6]}", "target_roles": ["waiter"]},
     {"manager": 201}),
    ("GET", "/api/v1/directives/inbox", None, EVERY_STAFF),
    # CRM cohorts + campaigns
    ("GET", "/api/v1/crm/cohorts", None, {"owner": 200, "manager": 200}),
    ("PUT", "/api/v1/crm/settings", lambda c: {"frequent_min": 4}, {"manager": 204}),
    ("GET", "/api/v1/campaigns", None, {"owner": 200, "manager": 200}),
    ("POST", "/api/v1/campaigns", lambda c: {"name": "Matrix", "cohort": "all", "message": "hello"},
     {"manager": 201}),
    ("GET", "/api/v1/campaigns/{campaign}", None, {"owner": 200, "manager": 200}),
    # super admin
    ("GET", "/api/v1/admin/groups", None, {"super_admin": 200}),
    ("GET", "/api/v1/admin/chains", None, {"super_admin": 200}),
    ("GET", "/api/v1/admin/chains/{group}", None, {"super_admin": 200}),
    ("GET", "/api/v1/admin/chains/{group}/governance", None, {"super_admin": 200}),
    ("GET", "/api/v1/admin/chains/{group}/ownership", None, {"super_admin": 200}),
    ("POST", "/api/v1/admin/chains/{group}/sub-owners",
     lambda c: {"owner": {"name": "Region", "username": "region1", "password": "password123"}}, {"super_admin": 201}),
    ("GET", "/api/v1/admin/independents", None, {"super_admin": 200}),
    ("POST", "/api/v1/admin/groups", lambda c: {"name": "G2"}, {"super_admin": 201}),
    ("POST", "/api/v1/admin/chains/{group}/master/password", None, {"super_admin": 200}),
    ("PATCH", "/api/v1/admin/groups/{group}", lambda c: {"name": "G renamed"}, {"super_admin": 200}),
    ("GET", "/api/v1/admin/restaurants", None, {"super_admin": 200}),
    ("GET", "/api/v1/admin/restaurants/{rest}", None, {"super_admin": 200}),
    ("PATCH", "/api/v1/admin/restaurants/{rest}", lambda c: {"address": "x"}, {"super_admin": 200}),
    ("POST", "/api/v1/admin/restaurants", lambda c: {
        "name": "M", "slug": "matrix-place",
        "owner": {"name": "O", "username": "own", "password": "matrix-pass-1"}}, {"super_admin": 201}),
    ("POST", "/api/v1/admin/restaurants/{rest}/owner/reset-password",
     lambda c: {"password": "matrix-pass-1", "user_id": c["a_owner"]},
     {"super_admin": 204}),
    ("GET", "/api/v1/admin/audit", None, {"super_admin": 200}),
]

CASES = [(m, p, b, exp, role) for (m, p, b, exp) in MATRIX for role in ALL]


async def _ctx(world, login, path: str) -> dict:
    ctx = {
        "waiter": world.users[("A", "waiter")], "manager": world.users[("A", "manager")],
        "group": world.group_id, "rest": world.restaurants["A"], "a_owner": str(world.users[("A", "owner")]),
    }
    if any(k in path for k in ("{cat}", "{dish}", "{table}", "{bill}", "{order}", "/menu/dishes", "/bills",
                               "/stock/", "/orders", "/order")):
        m = await login("A", "manager")
        ctx["cat"] = (await m.post("/api/v1/menu/categories", json={"name": "Setup"})).json()["id"]
        ctx["dish"] = (await m.post(
            "/api/v1/menu/dishes", json={"name": "Setup dish", "category_id": ctx["cat"], "price": 100}
        )).json()["id"]
        ctx["table"] = (await m.post("/api/v1/tables", json={"number": 1})).json()["id"]
        ctx["ing"] = (await m.post("/api/v1/ingredients", json={"name": "Setup ing", "base_unit": "g"})).json()["id"]
        ctx["bill"] = (await m.post("/api/v1/bills", json={
            "items": [{"dish_id": ctx["dish"], "quantity": 1}], "payment_mode": "cash",
            "idempotency_key": "setup-key-1",
        })).json()["id"]
        ctx["order"] = (await m.post("/api/v1/orders", json={
            "table_id": ctx["table"], "idempotency_key": "setup-order-1",
            "items": [{"dish_id": ctx["dish"], "quantity": 1}]})).json()["id"]
    if "{campaign}" in path:
        m = await login("A", "manager")
        ctx["campaign"] = (await m.post("/api/v1/campaigns", json={
            "name": "Setup", "cohort": "all", "message": "hello"})).json()["id"]
    return ctx


@pytest.mark.parametrize(
    "method, path, body, expected, role", CASES, ids=[f"{c[0]} {c[1]} [{c[4]}] {i}" for i, c in enumerate(CASES)]
)
async def test_role_matrix(world, login, anon, method, path, body, expected, role):
    ctx = await _ctx(world, login, path)
    url = path.format(**ctx)
    if role == "anonymous":
        client, want = anon, 401
    else:
        client = await login(None if role == "super_admin" else "A", role)
        want = expected.get(role, 403)
    kwargs = {"json": body(ctx)} if body else {}
    r = await client.request(method, url, **kwargs)
    assert r.status_code == want, r.text
    if want in (401, 403):
        assert r.json()["error"]["code"] in ("UNAUTHENTICATED", "FORBIDDEN")
