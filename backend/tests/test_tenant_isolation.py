"""Hard rule 1: restaurant A can never read or change restaurant B's data.

Isolation is enforced in the services (every query filters by the caller's restaurant_id), so these
HTTP-level tests are the safety net: every tenant endpoint added later gets a case here."""

from tests.conftest import ROLES


async def test_every_staff_endpoint_with_b_ids_returns_404(world, login):
    c = await login("A", "manager")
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


# ---------- menu and tables (step 3) ----------

async def _b_menu_and_tables(login):
    """Restaurant B's manager builds a menu and two tables; returns (category, dish, table) ids."""
    b = await login("B", "manager")
    cat = (await b.post("/api/v1/menu/categories", json={"name": "B Secret Cat"})).json()["id"]
    dish = (await b.post("/api/v1/menu/dishes", json={"name": "B Secret Dish", "category_id": cat, "price": 99})).json()
    tables = (await b.post("/api/v1/tables/bulk", json={"count": 2})).json()
    return cat, dish["id"], tables[0]


async def test_menu_and_table_endpoints_with_b_ids_return_404(world, login):
    cat, dish, table = await _b_menu_and_tables(login)
    a = await login("A", "manager")
    a_cat = (await a.post("/api/v1/menu/categories", json={"name": "Mine"})).json()["id"]
    for r in [
        await a.patch(f"/api/v1/menu/categories/{cat}", json={"name": "pwned"}),
        await a.patch(f"/api/v1/menu/dishes/{dish}", json={"price": 1}),
        await a.patch(f"/api/v1/menu/dishes/{dish}/availability", json={"available": False}),
        await a.post("/api/v1/menu/dishes", json={"name": "x", "category_id": cat, "price": 10}),
        await a.patch(f"/api/v1/menu/dishes/{dish}", json={"category_id": a_cat}),
        await a.patch(f"/api/v1/tables/{table['id']}", json={"label": "pwned"}),
        await a.post(f"/api/v1/tables/{table['id']}/regenerate-token"),
        await a.get(f"/api/v1/tables/{table['id']}/qr"),
    ]:
        assert r.status_code == 404, r.text
        assert "B Secret" not in r.text and table["url"] not in r.text
    # Moving one of A's dishes into B's category is also refused
    a_dish = (await a.post("/api/v1/menu/dishes", json={"name": "A dish", "category_id": a_cat, "price": 50})).json()
    assert (await a.patch(f"/api/v1/menu/dishes/{a_dish['id']}", json={"category_id": cat})).status_code == 404

    for path in ("/api/v1/menu/categories?include_archived=true", "/api/v1/menu/dishes?include_archived=true",
                 "/api/v1/tables"):
        body = (await a.get(path)).text
        assert "B Secret" not in body and table["url"] not in body and str(cat) not in body

    kitchen = await login("A", "kitchen")
    assert (await kitchen.patch(f"/api/v1/menu/dishes/{dish}/availability", json={"available": False})
            ).status_code == 404

    b = await login("B", "manager")
    dishes = (await b.get("/api/v1/menu/dishes")).json()
    assert dishes[0]["price"] == "99.00" and dishes[0]["available"] is True
    assert (await b.get("/api/v1/tables")).json()[0]["label"] == "T1"


async def test_guest_token_of_b_does_not_open_a(world, login, anon):
    _, _, table = await _b_menu_and_tables(login)
    token = table["url"].rsplit("/", 1)[1]
    r = await anon.get(f"/api/v1/public/{world.slugs['A']}/t/{token}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    assert (await anon.get(f"/api/v1/public/{world.slugs['B']}/t/{token}")).status_code == 200
    assert "B Secret" not in (await anon.get(f"/api/v1/public/{world.slugs['A']}/menu")).text


# ---------- inventory, bills, CRM, expenses ----------

async def test_inventory_bills_crm_expenses_with_b_ids_return_404(world, login):
    import uuid

    b = await login("B", "manager")
    await b.post("/api/v1/menu/sample")
    await b.post("/api/v1/recipes/sample")
    b_dish = (await b.get("/api/v1/menu/dishes")).json()[0]["id"]
    b_ing = (await b.get("/api/v1/ingredients")).json()[0]["id"]
    b_bill = (await b.post("/api/v1/bills", json={
        "items": [{"dish_id": b_dish, "quantity": 1}], "payment_mode": "cash", "customer_phone": "9822222222",
        "idempotency_key": uuid.uuid4().hex})).json()
    b_exp = (await b.post("/api/v1/expenses", json={"category": "water", "amount": 77,
                                                    "expense_date": "2026-12-01"})).json()["id"]
    b_cust = (await b.get("/api/v1/customers")).json()[0]["id"]

    a = await login("A", "manager")
    await a.post("/api/v1/menu/sample")
    a_dish = (await a.get("/api/v1/menu/dishes")).json()[0]["id"]
    a_ing = (await a.post("/api/v1/ingredients", json={"name": "A salt", "base_unit": "g"})).json()["id"]
    for r in [
        await a.patch(f"/api/v1/ingredients/{b_ing}", json={"reorder_level": 1}),
        await a.post("/api/v1/stock/purchase", json={"ingredient_id": b_ing, "quantity": 5}),
        await a.post("/api/v1/stock/count", json={"ingredient_id": b_ing, "quantity": 0}),
        await a.get(f"/api/v1/recipes/{b_dish}"),
        await a.put(f"/api/v1/recipes/{b_dish}", json={"lines": [{"ingredient_id": a_ing, "quantity": 1}]}),
        await a.put(f"/api/v1/recipes/{a_dish}", json={"lines": [{"ingredient_id": b_ing, "quantity": 1}]}),
        await a.get(f"/api/v1/bills/{b_bill['id']}"),
        await a.post(f"/api/v1/bills/{b_bill['id']}/void", json={"reason": "pwned"}),
        await a.post("/api/v1/bills", json={"items": [{"dish_id": b_dish, "quantity": 1}], "payment_mode": "cash",
                                            "idempotency_key": uuid.uuid4().hex}),
        await a.patch(f"/api/v1/expenses/{b_exp}", json={"amount": 1}),
        await a.delete(f"/api/v1/expenses/{b_exp}"),
        await a.patch(f"/api/v1/customers/{b_cust}/consent", json={"opt_in": True, "wording_shown": "pwned!"}),
    ]:
        assert r.status_code == 404, r.text
    for path in ("/api/v1/ingredients", "/api/v1/stock/movements", "/api/v1/recipes", "/api/v1/bills",
                 "/api/v1/customers", "/api/v1/expenses", "/api/v1/dashboard/hub"):
        body = (await a.get(path)).text
        assert b_ing not in body and b_bill["id"] not in body and "9822222222" not in body and b_exp not in body
    # Replaying B's idempotency key from A creates A's own bill, never returns B's
    r = await a.post("/api/v1/bills", json={"items": [{"dish_id": a_dish, "quantity": 1}], "payment_mode": "cash",
                                            "idempotency_key": "same-key-123"})
    r2 = await b.post("/api/v1/bills", json={"items": [{"dish_id": b_dish, "quantity": 1}], "payment_mode": "cash",
                                             "idempotency_key": "same-key-123"})
    assert r.json()["id"] != r2.json()["id"]
    # B is untouched
    assert (await b.get(f"/api/v1/bills/{b_bill['id']}")).json()["voided"] is False
    assert (await b.get("/api/v1/expenses")).json()[0]["amount"] == "77.00"


# ---------- orders, WhatsApp, campaigns, owner overview ----------

async def test_orders_campaigns_with_b_ids_return_404(world, login):
    import uuid

    b = await login("B", "manager")
    await b.post("/api/v1/menu/sample")
    b_dish = (await b.get("/api/v1/menu/dishes")).json()[0]["id"]
    b_table = (await b.post("/api/v1/tables", json={"number": 3})).json()["id"]
    b_order = (await b.post("/api/v1/orders", json={"table_id": b_table, "idempotency_key": uuid.uuid4().hex,
                                                    "items": [{"dish_id": b_dish, "quantity": 1}]})).json()["id"]
    b_bill = (await b.post("/api/v1/bills", json={"items": [{"dish_id": b_dish, "quantity": 1}],
                                                  "payment_mode": "cash", "customer_phone": "9822222222",
                                                  "idempotency_key": uuid.uuid4().hex})).json()["id"]
    b_camp = (await b.post("/api/v1/campaigns", json={"name": "B only", "cohort": "all",
                                                      "message": "B secret offer"})).json()["id"]

    a = await login("A", "manager")
    await a.post("/api/v1/menu/sample")
    a_dish = (await a.get("/api/v1/menu/dishes")).json()[0]["id"]
    a_table = (await a.post("/api/v1/tables", json={"number": 3})).json()["id"]
    for r in [
        await a.patch(f"/api/v1/orders/{b_order}/status", json={"status": "cooking"}),
        await a.get(f"/api/v1/orders/table/{b_table}"),
        await a.post("/api/v1/orders", json={"table_id": b_table, "idempotency_key": uuid.uuid4().hex,
                                             "items": [{"dish_id": a_dish, "quantity": 1}]}),
        await a.post("/api/v1/orders", json={"table_id": a_table, "idempotency_key": uuid.uuid4().hex,
                                             "items": [{"dish_id": b_dish, "quantity": 1}]}),
        await a.post("/api/v1/bills", json={"order_ids": [b_order], "payment_mode": "cash",
                                            "idempotency_key": uuid.uuid4().hex}),
        await a.post(f"/api/v1/bills/{b_bill}/send-whatsapp"),
        await a.get(f"/api/v1/campaigns/{b_camp}"),
        await a.post(f"/api/v1/campaigns/{b_camp}/send"),
    ]:
        assert r.status_code == 404, r.text
    for path in ("/api/v1/orders/active", "/api/v1/orders/open-tables", "/api/v1/orders/ready-feed",
                 "/api/v1/campaigns", "/api/v1/crm/cohorts", "/api/v1/dashboard/hub"):
        body = (await a.get(path)).text
        assert b_order not in body and b_camp not in body and "9822222222" not in body and "B secret" not in body
    body = (await (await login("A", "owner")).get("/api/v1/dashboard/owner")).text
    assert "Restaurant B" not in body
    # B's order is untouched
    assert (await b.get("/api/v1/orders/active")).json()[0]["status"] == "pending"
