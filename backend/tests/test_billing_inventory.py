"""Inventory + food pipeline: recipes, the append-only stock ledger, bill finalization with auto-depletion,
voids, CRM capture (blueprint §6.5, §6.6, §9, §10; acceptance checks 5-8)."""
import uuid

import psycopg
import pytest

from app.services import crm_service
from tests.conftest import SYNC_DSN

BILLS = "/api/v1/bills"


def key() -> str:
    return uuid.uuid4().hex


async def setup_sample(login):
    """Manager loads the §9.1 menu and §9.2/§9.1 ingredients + recipes; returns (manager client, dishes by name)."""
    m = await login("A", "manager")
    assert (await m.post("/api/v1/menu/sample")).status_code == 200
    r = await m.post("/api/v1/recipes/sample")
    assert r.json() == {"ingredients_created": 18, "recipes_created": 5}, r.text
    dishes = {d["name"]: d["id"] for d in (await m.get("/api/v1/menu/dishes")).json()}
    return m, dishes


async def stock(client) -> dict[str, int]:
    return {i["name"]: i["stock"] for i in (await client.get("/api/v1/ingredients")).json()}


async def test_worked_example_9_3_exact_seven_deductions(world, login):
    """Acceptance check 8: 2 x Classic Chicken Burger + 1 x Fresh Lime Soda."""
    m, dishes = await setup_sample(login)
    cashier = await login("A", "cashier")
    body = {"items": [{"dish_id": dishes["Classic Chicken Burger"], "quantity": 2, "note": "extra mayo, cut in half"},
                      {"dish_id": dishes["Fresh Lime Soda"], "quantity": 1}],
            "payment_mode": "upi", "idempotency_key": key()}
    r = await cashier.post(BILLS, json=body)
    assert r.status_code == 201, r.text
    bill = r.json()
    assert bill["total"] == "430.00" and bill["subtotal"] == "430.00" and bill["number"] == 1
    assert bill["lines"][0]["note"] == "extra mayo, cut in half" and bill["lines"][0]["unit_price"] == "180.00"

    moves = (await m.get("/api/v1/stock/movements")).json()
    sale = {mv["ingredient_name"]: mv["change_qty"] for mv in moves if mv["reason"] == "sale"}
    assert sale == {"Burger Bun": -2, "Chicken Patty": -300, "Mayonnaise": -40, "Lettuce": -30,
                    "Fresh Lime": -1, "Soda Water": -250, "Sugar Syrup": -30}
    assert all(mv["ref_bill_id"] == bill["id"] for mv in moves if mv["reason"] == "sale")
    s = await stock(m)
    assert s["Chicken Patty"] == -300 and s["Basmati Rice"] == 0  # negative allowed, untouched stays 0
    assert (await m.post("/api/v1/stock/rebuild")).json() == {"corrected": 0}


async def test_bill_numbers_sequential_and_idempotent(world, login):
    m, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    fries = dishes["Masala Fries"]
    k = key()
    first = await c.post(BILLS, json={"items": [{"dish_id": fries, "quantity": 1}], "payment_mode": "cash",
                                      "idempotency_key": k})
    replay = await c.post(BILLS, json={"items": [{"dish_id": fries, "quantity": 1}], "payment_mode": "cash",
                                       "idempotency_key": k})
    assert first.status_code == 201 and replay.status_code == 200
    assert replay.json()["id"] == first.json()["id"]
    second = (await c.post(BILLS, json={"items": [{"dish_id": fries, "quantity": 3}], "payment_mode": "card",
                                        "idempotency_key": key()})).json()
    assert [first.json()["number"], second["number"]] == [1, 2]
    assert (await stock(m))["Frozen French Fries"] == -150 * 4  # the replay deducted nothing
    # B has its own counter
    b = await login("B", "manager")
    await b.post("/api/v1/menu/sample")
    b_fries = next(d["id"] for d in (await b.get("/api/v1/menu/dishes")).json() if d["name"] == "Masala Fries")
    r = await b.post(BILLS, json={"items": [{"dish_id": b_fries, "quantity": 1}], "payment_mode": "cash",
                                  "idempotency_key": k})  # same key in another restaurant is fine
    assert r.status_code == 201 and r.json()["number"] == 1
    totals = (await c.get(f"{BILLS}/summary")).json()
    assert totals["bills"] == 2 and totals["total"] == "440.00"
    assert totals["by_mode"] == {"cash": "110.00", "card": "330.00"}


async def test_prices_come_from_the_server(world, login):
    _, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    body = {"items": [{"dish_id": dishes["Masala Fries"], "quantity": 1, "price": 1}], "payment_mode": "cash",
            "idempotency_key": key()}
    assert (await c.post(BILLS, json=body)).status_code == 422
    body = {"items": [{"dish_id": dishes["Masala Fries"], "quantity": 1}], "payment_mode": "cash",
            "total_paise": 1, "idempotency_key": key()}
    assert (await c.post(BILLS, json=body)).status_code == 422


async def test_discount_rules(world, login):
    _, dishes = await setup_sample(login)
    item = [{"dish_id": dishes["Fresh Lime Soda"], "quantity": 2}]
    c = await login("A", "cashier")
    r = await c.post(BILLS, json={"items": item, "payment_mode": "cash", "discount": 10, "idempotency_key": key()})
    assert r.status_code == 403
    m = await login("A", "manager")
    r = await m.post(BILLS, json={"items": item, "payment_mode": "cash", "discount": "15.50",
                                  "idempotency_key": key()})
    assert r.status_code == 201 and r.json()["total"] == "124.50" and r.json()["discount"] == "15.50"
    r = await m.post(BILLS, json={"items": item, "payment_mode": "cash", "discount": 141, "idempotency_key": key()})
    assert r.status_code == 422 and r.json()["error"]["code"] == "DISCOUNT_TOO_LARGE"


async def test_void_reverses_stock_and_crm(world, login):
    """Acceptance check 7."""
    m, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    r = await c.post(BILLS, json={"items": [{"dish_id": dishes["Hyderabadi Chicken Biryani"], "quantity": 2}],
                                  "payment_mode": "cash", "customer_phone": "98765 43210", "customer_name": "Ravi",
                                  "idempotency_key": key()})
    bill = r.json()
    assert (await stock(m))["Basmati Rice"] == -400
    cust = (await m.get("/api/v1/customers")).json()
    assert cust[0]["phone"] == "9876543210" and cust[0]["visit_count"] == 1 and cust[0]["total_spend"] == "480.00"

    assert (await c.post(f"{BILLS}/{bill['id']}/void", json={"reason": "wrong table"})).status_code == 403
    r = await m.post(f"{BILLS}/{bill['id']}/void", json={"reason": "wrong table"})
    assert r.status_code == 200 and r.json()["voided"] is True
    assert (await stock(m))["Basmati Rice"] == 0
    reasons = [mv["reason"] for mv in (await m.get("/api/v1/stock/movements")).json()]
    assert reasons.count("sale") == 4 and reasons.count("reversal") == 4  # rows added, never deleted
    cust = (await m.get("/api/v1/customers")).json()
    assert cust[0]["visit_count"] == 0 and cust[0]["total_spend"] == "0.00"
    again = await m.post(f"{BILLS}/{bill['id']}/void", json={"reason": "again"})
    assert again.status_code == 409
    assert (await c.get(f"{BILLS}/summary")).json()["bills"] == 0


async def test_stock_ledger_is_append_only(world, login):
    m, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    await c.post(BILLS, json={"items": [{"dish_id": dishes["Masala Fries"], "quantity": 1}], "payment_mode": "cash",
                              "idempotency_key": key()})
    with psycopg.connect(SYNC_DSN, autocommit=True) as conn:
        for sql in ("UPDATE stock_movements SET change_qty = 0", "DELETE FROM stock_movements"):
            with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
                conn.execute(sql)


async def test_purchase_waste_count_and_costs(world, login):
    m = await login("A", "manager")
    r = await m.post("/api/v1/ingredients", json={"name": "Paneer", "base_unit": "g", "cost": "400",
                                                  "reorder_level": 1000, "opening_stock": 500})
    ing = r.json()
    assert r.status_code == 201 and ing["display_unit"] == "kg" and ing["cost"] == "400.00"
    assert ing["stock"] == 500 and ing["low_stock"] is True
    k = key()
    for _ in range(2):  # retried purchase on bad Wi-Fi counts once
        r = await m.post("/api/v1/stock/purchase", json={"ingredient_id": ing["id"], "quantity": 2000,
                                                         "cost": "380", "idempotency_key": k})
    assert r.json()["stock"] == 2500 and r.json()["cost"] == "380.00" and r.json()["low_stock"] is False
    r = await m.post("/api/v1/stock/waste", json={"ingredient_id": ing["id"], "quantity": 100, "note": "spoilt"})
    assert r.json()["stock"] == 2400
    r = await m.post("/api/v1/stock/count", json={"ingredient_id": ing["id"], "quantity": 2350})
    assert r.json()["stock"] == 2350
    reasons = [mv["reason"] for mv in (await m.get("/api/v1/stock/movements")).json()]
    assert reasons == ["count", "waste", "purchase", "opening"]
    assert (await m.post("/api/v1/stock/waste", json={"ingredient_id": ing["id"], "quantity": 0})).status_code == 422
    assert (await m.post("/api/v1/stock/steal", json={"ingredient_id": ing["id"], "quantity": 1})).status_code == 422
    r = await m.post("/api/v1/ingredients", json={"name": "Paneer", "base_unit": "g"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "INGREDIENT_EXISTS"


async def test_recipe_editing_and_cost_per_serving(world, login):
    m = await login("A", "manager")
    cat = (await m.post("/api/v1/menu/categories", json={"name": "Snacks"})).json()["id"]
    dish = (await m.post("/api/v1/menu/dishes", json={"name": "Paneer Roll", "category_id": cat, "price": 150})).json()
    paneer = (await m.post("/api/v1/ingredients", json={"name": "Paneer", "base_unit": "g", "cost": 400})).json()
    roti = (await m.post("/api/v1/ingredients", json={"name": "Roti", "base_unit": "pc"})).json()
    r = await m.put(f"/api/v1/recipes/{dish['id']}", json={"lines": [
        {"ingredient_id": paneer["id"], "quantity": 80}, {"ingredient_id": roti["id"], "quantity": 1}]})
    assert r.status_code == 200 and r.json()["cost_incomplete"] is True and r.json()["cost_per_serving"] is None
    await m.patch(f"/api/v1/ingredients/{roti['id']}", json={"cost": "6.50"})
    r = (await m.get(f"/api/v1/recipes/{dish['id']}")).json()
    assert r["cost_per_serving"] == "38.50" and r["cost_incomplete"] is False  # 80 g x ₹0.40 + ₹6.50
    dup = await m.put(f"/api/v1/recipes/{dish['id']}", json={"lines": [
        {"ingredient_id": roti["id"], "quantity": 1}, {"ingredient_id": roti["id"], "quantity": 2}]})
    assert dup.status_code == 422
    r = await m.put(f"/api/v1/recipes/{dish['id']}", json={"lines": [{"ingredient_id": roti["id"], "quantity": 2}]})
    assert [(x["ingredient_name"], x["quantity"]) for x in r.json()["lines"]] == [("Roti", 2)]
    kitchen = await login("A", "kitchen")
    assert (await kitchen.get(f"/api/v1/recipes/{dish['id']}")).status_code == 200
    assert (await kitchen.put(f"/api/v1/recipes/{dish['id']}", json={"lines": []})).status_code == 403


async def test_crm_capture_consent_and_segments(world, login):
    m, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    soda = dishes["Fresh Lime Soda"]
    for consent in (False, True):
        r = await c.post(BILLS, json={"items": [{"dish_id": soda, "quantity": 1}], "payment_mode": "cash",
                                      "customer_phone": "+91 91234 56789", "whatsapp_consent": consent,
                                      "idempotency_key": key()})
        assert r.status_code == 201
    cust = (await m.get("/api/v1/customers")).json()
    assert len(cust) == 1
    assert cust[0]["visit_count"] == 2 and cust[0]["visits_30d"] == 2 and cust[0]["segment"] == "occasional"
    assert cust[0]["whatsapp_opt_in"] is True
    r = await c.post(BILLS, json={"items": [{"dish_id": soda, "quantity": 1}], "payment_mode": "cash",
                                  "customer_phone": "12345", "idempotency_key": key()})
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_PHONE"
    r = await m.patch(f"/api/v1/customers/{cust[0]['id']}/consent",
                      json={"opt_in": False, "wording_shown": "Customer asked to stop"})
    assert r.status_code == 204
    assert (await m.get("/api/v1/customers", params={"segment": "occasional"})).json()[0]["whatsapp_opt_in"] is False
    # B never sees A's customers
    assert (await (await login("B", "manager")).get("/api/v1/customers")).json() == []


async def test_crm_failure_never_fails_payment(world, login, monkeypatch):
    """Hard rule 10 / acceptance check 6."""
    _, dishes = await setup_sample(login)

    async def broken(*args, **kwargs):
        raise RuntimeError("CRM is down")

    monkeypatch.setattr(crm_service, "_apply", broken)
    c = await login("A", "cashier")
    r = await c.post(BILLS, json={"items": [{"dish_id": dishes["Masala Fries"], "quantity": 1}],
                                  "payment_mode": "upi", "customer_phone": "9876543210", "idempotency_key": key()})
    assert r.status_code == 201 and r.json()["total"] == "110.00"


async def test_force_stop_halts_billing_and_inventory(world, login):
    m, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    admin = await login(None, "super_admin")
    await admin.patch(f"/api/v1/admin/restaurants/{world.restaurants['A']}", json={"active": False})
    r = await c.post(BILLS, json={"items": [{"dish_id": dishes["Masala Fries"], "quantity": 1}],
                                  "payment_mode": "cash", "idempotency_key": key()})
    assert r.status_code == 403 and r.json()["error"]["code"] == "RESTAURANT_SUSPENDED"
    for path in ("/api/v1/ingredients", "/api/v1/expenses", "/api/v1/dashboard/hub"):
        assert (await m.get(path)).status_code == 403
