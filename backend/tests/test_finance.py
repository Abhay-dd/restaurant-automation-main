"""Overhead bills (expenses) and the profit dashboard (blueprint §11, acceptance check 10)."""
import uuid

from app.utils.time import today_ist

EXP = "/api/v1/expenses"


def expense(**kw):
    body = {"category": "electricity", "amount": "1500", "expense_date": str(today_ist())}
    body.update(kw)
    return body


async def test_expense_categories_and_salary_roles(world, login):
    m = await login("A", "manager")
    r = await m.post(EXP, json=expense(category="salary", salary_role="waiter", amount=12000, note="Ramesh"))
    assert r.status_code == 201 and r.json()["salary_role"] == "waiter" and r.json()["amount"] == "12000.00"
    assert r.json()["period_month"] == today_ist().strftime("%Y-%m")
    for bad in (expense(category="salary"), expense(salary_role="waiter"), expense(category="gas"),
                expense(amount=0), expense(amount="10.555"), expense(category="salary", salary_role="chef")):
        assert (await m.post(EXP, json=bad)).status_code == 422, bad
    owner = await login("A", "owner")
    assert (await owner.post(EXP, json=expense(category="water", amount=300))).status_code == 201
    listed = (await m.get(EXP)).json()
    assert {e["category"] for e in listed} == {"salary", "water"}
    assert [e["category"] for e in (await m.get(EXP, params={"category": "water"})).json()] == ["water"]
    for role in ("cashier", "kitchen", "waiter"):
        assert (await (await login("A", role)).get(EXP)).status_code == 403


async def test_edit_and_delete_expense(world, login):
    m = await login("A", "manager")
    e = (await m.post(EXP, json=expense())).json()
    r = await m.patch(f"{EXP}/{e['id']}", json={"amount": "1750.25", "note": "Dec bill"})
    assert r.json()["amount_paise"] == 175025 and r.json()["note"] == "Dec bill"
    assert (await m.delete(f"{EXP}/{e['id']}")).status_code == 204
    assert (await m.get(EXP)).json() == []
    # B cannot touch A's expense
    e = (await m.post(EXP, json=expense())).json()
    b = await login("B", "manager")
    assert (await b.patch(f"{EXP}/{e['id']}", json={"amount": 1})).status_code == 404
    assert (await b.delete(f"{EXP}/{e['id']}")).status_code == 404
    assert (await b.get(EXP)).json() == []


async def test_net_profit_on_a_seeded_day(world, login):
    """Acceptance check 10: net = revenue - COGS - overhead - utilities, to the paisa."""
    m = await login("A", "manager")
    await m.post("/api/v1/menu/sample")
    await m.post("/api/v1/recipes/sample")
    ings = {i["name"]: i["id"] for i in (await m.get("/api/v1/ingredients")).json()}
    for name, cost in (("Burger Bun", "10"), ("Chicken Patty", "400"), ("Mayonnaise", "200"), ("Lettuce", "100")):
        assert (await m.patch(f"/api/v1/ingredients/{ings[name]}", json={"cost": cost})).status_code == 200
    burger = next(d["id"] for d in (await m.get("/api/v1/menu/dishes")).json()
                  if d["name"] == "Classic Chicken Burger")
    recipe = (await m.get(f"/api/v1/recipes/{burger}")).json()
    assert recipe["cost_per_serving"] == "75.50"  # ₹10 + 150 g x ₹0.40 + 20 g x ₹0.20 + 15 g x ₹0.10

    c = await login("A", "cashier")
    r = await c.post("/api/v1/bills", json={"items": [{"dish_id": burger, "quantity": 2}], "payment_mode": "cash",
                                            "idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 201
    for body in (expense(category="salary", salary_role="waiter", amount=100),
                 expense(category="salary", salary_role="kitchen", amount=40),
                 expense(category="electricity", amount=50), expense(category="water", amount=20),
                 expense(category="rent", amount=10)):
        assert (await m.post(EXP, json=body)).status_code == 201

    today = str(today_ist())
    s = (await m.get("/api/v1/dashboard/summary", params={"start": today, "end": today})).json()
    assert s["gross_revenue"] == "360.00" and s["bills"] == 1 and s["average_bill"] == "360.00"
    assert s["cogs"] == "151.00" and s["cogs_incomplete"] is False
    assert s["gross_profit"] == "209.00"
    assert s["overhead"] == "150.00" and s["utilities"] == "70.00"
    assert s["salary_by_role"] == {"kitchen": "40.00", "waiter": "100.00"}
    assert s["net_profit"] == "-11.00"  # 360 - 151 - 150 - 70
    assert s["top_dishes"] == [{"name": "Classic Chicken Burger", "quantity": 2, "revenue": "360.00"}]

    # A sale with an uncosted ingredient flags COGS as incomplete
    soda = next(d["id"] for d in (await m.get("/api/v1/menu/dishes")).json() if d["name"] == "Fresh Lime Soda")
    await c.post("/api/v1/bills", json={"items": [{"dish_id": soda, "quantity": 1}], "payment_mode": "upi",
                                        "idempotency_key": uuid.uuid4().hex})
    s = (await m.get("/api/v1/dashboard/summary", params={"start": today, "end": today})).json()
    assert s["cogs_incomplete"] is True and s["gross_revenue"] == "430.00"

    # Owner sees the same numbers; B sees nothing of A
    owner = (await (await login("A", "owner")).get("/api/v1/dashboard/summary")).json()
    assert owner["gross_revenue"] == "430.00"
    b = (await (await login("B", "manager")).get("/api/v1/dashboard/summary")).json()
    assert b["gross_revenue"] == "0.00" and b["overhead"] == "0.00"


async def test_manager_hub_aggregates_everything(world, login):
    m = await login("A", "manager")
    await m.post("/api/v1/menu/sample")
    await m.post("/api/v1/recipes/sample")
    await m.patch(f"/api/v1/staff/{world.users[('A', 'waiter')]}/duty", json={"on_duty": True})
    await m.post(EXP, json=expense(amount=999))
    fries = next(d["id"] for d in (await m.get("/api/v1/menu/dishes")).json() if d["name"] == "Masala Fries")
    await m.post("/api/v1/bills", json={"items": [{"dish_id": fries, "quantity": 1}], "payment_mode": "cash",
                                        "customer_phone": "9811111111", "whatsapp_consent": True,
                                        "idempotency_key": uuid.uuid4().hex})
    hub = (await m.get("/api/v1/dashboard/hub")).json()
    assert [s["name"] for s in hub["staff_online"]] == ["A waiter"]
    assert {i["name"] for i in hub["low_stock"]} >= {"Frozen French Fries", "Cooking Oil"}
    assert hub["today"]["gross_revenue"] == "110.00" and hub["month"]["utilities"] == "999.00"
    assert hub["customers"]["total"] == 1 and hub["customers"]["opted_in"] == 1
    for role in ("cashier", "kitchen", "waiter"):
        assert (await (await login("A", role)).get("/api/v1/dashboard/hub")).status_code == 403
