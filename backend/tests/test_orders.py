"""Orders (blueprint v3 §3A/§3B): portions, guest + waiter orders with notes, kitchen statuses, waiter ready
feed, POS pre-fill from a table's orders, portion-scaled stock deduction, WhatsApp PDF bill."""
import uuid

import pytest

from app.config import settings
from app.services import order_service, whatsapp_service
from tests.conftest import configure_whatsapp
from tests.test_billing_inventory import setup_sample, stock


def key() -> str:
    return uuid.uuid4().hex


async def _table(m) -> tuple[str, str]:
    t = (await m.post("/api/v1/tables", json={"number": 7})).json()
    return t["id"], t["url"].rsplit("/", 1)[1]


async def _with_portions(login):
    m, dishes = await setup_sample(login)
    burger = dishes["Classic Chicken Burger"]
    r = await m.patch(f"/api/v1/menu/dishes/{burger}", json={"price_half": "100", "price_quarter": "60"})
    assert r.status_code == 200 and r.json()["price_half"] == "100.00" and r.json()["price_quarter"] == "60.00"
    table_id, token = await _table(m)
    return m, dishes, burger, table_id, token


async def test_portions_on_menu_and_clearing_one(world, login, anon):
    m, dishes, burger, _, _ = await _with_portions(login)
    menu = (await anon.get(f"/api/v1/public/{world.slugs['A']}/menu")).json()
    d = next(d for c in menu["categories"] for d in c["dishes"] if d["id"] == burger)
    assert d["portions"] == {"full": "180.00", "half": "100.00", "quarter": "60.00"}
    r = await m.patch(f"/api/v1/menu/dishes/{burger}", json={"price_quarter": None})
    assert r.json()["price_quarter"] is None and r.json()["price_half"] == "100.00"


async def test_guest_order_to_kitchen_to_waiter_to_bill(world, login, anon):
    m, dishes, burger, table_id, token = await _with_portions(login)
    slug = world.slugs["A"]
    body = {"items": [{"dish_id": burger, "portion": "half", "quantity": 1, "note": "no onion"},
                      {"dish_id": burger, "portion": "quarter", "quantity": 1}],
            "order_note": "birthday", "idempotency_key": key()}
    r = await anon.post(f"/api/v1/public/{slug}/t/{token}/orders", json=body)
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["total"] == "160.00" and order["status"] == "pending" and order["items"][0]["note"] == "no onion"
    assert order["table_id"] == table_id
    # same key -> same order, 200
    again = await anon.post(f"/api/v1/public/{slug}/t/{token}/orders", json=body)
    assert again.status_code == 200 and again.json()["id"] == order["id"]

    kitchen, waiter, cashier = await login("A", "kitchen"), await login("A", "waiter"), await login("A", "cashier")
    kds = (await kitchen.get("/api/v1/orders/active")).json()
    assert [o["id"] for o in kds] == [order["id"]]
    assert "160" not in str(kds) and kds[0]["total"] is None  # the kitchen never sees prices

    oid = order["id"]
    # bill before ready -> refused
    early = await cashier.post("/api/v1/bills", json={"order_ids": [oid], "payment_mode": "cash",
                                                      "idempotency_key": key()})
    assert early.status_code == 409 and early.json()["error"]["code"] == "ORDER_NOT_READY"
    # role rules
    assert (await waiter.patch(f"/api/v1/orders/{oid}/status", json={"status": "cooking"})).status_code == 403
    assert (await kitchen.patch(f"/api/v1/orders/{oid}/status", json={"status": "ready"})).status_code == 409
    assert (await kitchen.patch(f"/api/v1/orders/{oid}/status", json={"status": "cooking"})).status_code == 200
    # the guest can no longer cancel once cooking
    tr = order["tracking_token"]
    assert (await anon.patch(f"/api/v1/public/orders/{tr}/cancel")).status_code == 409

    feed = (await waiter.get("/api/v1/orders/ready-feed")).json()
    assert feed["ready"] == []
    r = await kitchen.patch(f"/api/v1/orders/{oid}/status", json={"status": "ready"})
    assert r.status_code == 200 and r.json()["status"] == "ready"
    feed2 = (await waiter.get("/api/v1/orders/ready-feed")).json()
    assert [o["id"] for o in feed2["ready"]] == [oid]  # guest orders notify every waiter
    later = (await waiter.get("/api/v1/orders/ready-feed", params={"since": feed2["now"]})).json()
    assert later["ready"] == []
    assert (await anon.get(f"/api/v1/public/orders/{tr}")).json()["status"] == "ready"
    assert (await kitchen.patch(f"/api/v1/orders/{oid}/status", json={"status": "served"})).status_code == 403
    assert (await waiter.patch(f"/api/v1/orders/{oid}/status", json={"status": "served"})).status_code == 200

    # POS: the table shows up, pre-filled
    tables = (await cashier.get("/api/v1/orders/open-tables")).json()
    assert tables == [{"table_id": table_id, "table_label": tables[0]["table_label"], "orders": 1,
                       "billable_orders": 1, "total": "160.00"}]
    pre = (await cashier.get(f"/api/v1/orders/table/{table_id}")).json()
    assert pre["billable_total"] == "160.00"

    before = await stock(m)
    r = await cashier.post("/api/v1/bills", json={"order_ids": [oid], "payment_mode": "upi",
                                                  "idempotency_key": key()})
    assert r.status_code == 201, r.text
    bill = r.json()
    assert bill["total"] == "160.00" and bill["table_label"] == pre["table_label"]
    assert [(li["portion"], li["unit_price"], li["note"]) for li in bill["lines"]] == [
        ("half", "100.00", "no onion"), ("quarter", "60.00", None)]
    # 3/4 of a full burger recipe, rounded half up per ingredient: bun 0.75->1, patty 112.5->113,
    # mayo 15, lettuce 11.25->11
    after = await stock(m)
    assert {k: before[k] - after[k] for k in before if before[k] != after[k]} == {
        "Burger Bun": 1, "Chicken Patty": 113, "Mayonnaise": 15, "Lettuce": 11}
    # the order is paid and gone from the floor; it cannot be billed twice
    assert (await cashier.get("/api/v1/orders/open-tables")).json() == []
    twice = await cashier.post("/api/v1/bills", json={"order_ids": [oid], "payment_mode": "cash",
                                                      "idempotency_key": key()})
    assert twice.status_code == 409 and twice.json()["error"]["code"] == "ALREADY_PAID"


async def test_waiter_order_and_extra_items_on_one_bill(world, login):
    m, dishes, burger, table_id, _ = await _with_portions(login)
    waiter, kitchen, cashier = await login("A", "waiter"), await login("A", "kitchen"), await login("A", "cashier")
    r = await waiter.post("/api/v1/orders", json={"table_id": table_id, "idempotency_key": key(),
                                                  "items": [{"dish_id": burger, "quantity": 2}]})
    assert r.status_code == 201 and r.json()["source"] == "waiter" and r.json()["total"] == "360.00"
    oid = r.json()["id"]
    for s in ("cooking", "ready"):
        await kitchen.patch(f"/api/v1/orders/{oid}/status", json={"status": s})
    # the owning waiter sees it in the feed; another restaurant's waiter never does
    assert [o["id"] for o in (await waiter.get("/api/v1/orders/ready-feed")).json()["ready"]] == [oid]
    bill = (await cashier.post("/api/v1/bills", json={
        "order_ids": [oid], "items": [{"dish_id": dishes["Fresh Lime Soda"], "quantity": 1}],
        "payment_mode": "cash", "idempotency_key": key()})).json()
    assert bill["total"] == "430.00" and len(bill["lines"]) == 2


async def test_order_validation(world, login, anon):
    m, dishes, burger, table_id, token = await _with_portions(login)
    slug = world.slugs["A"]
    url = f"/api/v1/public/{slug}/t/{token}/orders"
    fries = dishes["Masala Fries"]

    def body(**item):
        return {"items": [{"dish_id": fries, "quantity": 1, **item}], "idempotency_key": key()}

    r = await anon.post(url, json=body(portion="half"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "PORTION_UNAVAILABLE"
    assert (await anon.post(url, json=body(price="1.00"))).status_code == 422  # guests can never send prices
    await m.patch(f"/api/v1/menu/dishes/{fries}/availability", json={"available": False})
    r = await anon.post(url, json=body())
    assert r.status_code == 422 and r.json()["error"]["code"] == "DISH_SOLD_OUT"
    assert (await anon.post(f"/api/v1/public/{slug}/t/unknown-token-x/orders", json=body())).status_code == 404

    # cancel: reason required, guest may cancel while pending
    waiter = await login("A", "waiter")
    o = (await anon.post(url, json={"items": [{"dish_id": burger, "quantity": 1}], "idempotency_key": key()})).json()
    r = await waiter.patch(f"/api/v1/orders/{o['id']}/status", json={"status": "cancelled"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "REASON_REQUIRED"
    r = await anon.patch(f"/api/v1/public/orders/{o['tracking_token']}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    o2 = (await anon.post(url, json={"items": [{"dish_id": burger, "quantity": 1}], "idempotency_key": key()})).json()
    r = await waiter.patch(f"/api/v1/orders/{o2['id']}/status", json={"status": "cancelled", "reason": "left"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert (await anon.get("/api/v1/public/orders/not-a-real-token")).status_code == 404


async def test_guest_rate_limit_per_table_token(world, login, anon, monkeypatch):
    monkeypatch.setattr(settings, "GUEST_ORDER_LIMIT", 2)
    _, _, burger, _, token = await _with_portions(login)
    url = f"/api/v1/public/{world.slugs['A']}/t/{token}/orders"
    codes = [(await anon.post(url, json={"items": [{"dish_id": burger, "quantity": 1}],
                                         "idempotency_key": key()})).status_code for _ in range(3)]
    assert codes == [201, 201, 429]
    order_service._guest_hits.clear()


async def test_force_stop_blocks_guest_orders(world, login, anon):
    _, _, burger, _, token = await _with_portions(login)
    admin = await login(None, "super_admin")
    await admin.patch(f"/api/v1/admin/restaurants/{world.restaurants['A']}", json={"active": False})
    r = await anon.post(f"/api/v1/public/{world.slugs['A']}/t/{token}/orders",
                        json={"items": [{"dish_id": burger, "quantity": 1}], "idempotency_key": key()})
    assert r.status_code == 403 and r.json()["error"]["code"] == "SERVICE_PAUSED"


# ---------- WhatsApp PDF bill ----------

@pytest.fixture
def fake_whatsapp(world, monkeypatch):
    sent: list[dict] = []

    class Resp:
        status_code = 200
        text = ""

        @staticmethod
        def json():
            return {"messages": [{"id": f"wamid.{len(sent)}"}]}

    async def _post(url, headers, payload):
        sent.append(payload)
        return Resp()

    configure_whatsapp(world.group_id)  # the chain's key, as saved on the WhatsApp API Configuration page
    monkeypatch.setattr(whatsapp_service, "_post", _post)
    return sent


async def test_bill_whatsapp_pdf_sent_after_payment(world, login, anon, fake_whatsapp):
    _, dishes = await setup_sample(login)
    cashier = await login("A", "cashier")
    r = await cashier.post("/api/v1/bills", json={
        "items": [{"dish_id": dishes["Masala Fries"], "quantity": 1}], "payment_mode": "cash",
        "customer_phone": "9811111111", "idempotency_key": key()})
    assert r.status_code == 201
    bill = r.json()
    assert len(fake_whatsapp) == 1
    msg = fake_whatsapp[0]
    assert msg["to"] == "919811111111" and msg["document"]["link"] == bill["pdf_url"]
    got = (await cashier.get(f"/api/v1/bills/{bill['id']}")).json()
    assert got["whatsapp_status"] == "sent"
    # public bill: no login, no phone number in it, real PDF
    token = bill["pdf_url"].split("/bills/")[1].split("/")[0]
    page = await anon.get(f"/api/v1/public/bills/{token}")
    assert page.status_code == 200 and "9811111111" not in page.text and page.json()["total"] == bill["total"]
    pdf = await anon.get(f"/api/v1/public/bills/{token}/pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
    assert (await anon.get("/api/v1/public/bills/unknown-bill-token/pdf")).status_code == 404
    # resend
    r = await cashier.post(f"/api/v1/bills/{bill['id']}/send-whatsapp")
    assert r.json() == {"status": "sent", "error": None} and len(fake_whatsapp) == 2


async def test_whatsapp_failure_never_fails_the_payment(world, login, monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("network down")

    configure_whatsapp(world.group_id)
    monkeypatch.setattr(whatsapp_service, "_post", boom)
    _, dishes = await setup_sample(login)
    cashier = await login("A", "cashier")
    r = await cashier.post("/api/v1/bills", json={
        "items": [{"dish_id": dishes["Masala Fries"], "quantity": 1}], "payment_mode": "cash",
        "customer_phone": "9811111111", "idempotency_key": key()})
    assert r.status_code == 201
    got = (await cashier.get(f"/api/v1/bills/{r.json()['id']}")).json()
    assert got["whatsapp_status"] == "failed" and "network down" in got["whatsapp_error"]


async def test_whatsapp_not_configured_is_skipped(world, login):
    _, dishes = await setup_sample(login)
    cashier = await login("A", "cashier")
    r = await cashier.post("/api/v1/bills", json={
        "items": [{"dish_id": dishes["Masala Fries"], "quantity": 1}], "payment_mode": "cash",
        "customer_phone": "9811111111", "idempotency_key": key()})
    got = (await cashier.get(f"/api/v1/bills/{r.json()['id']}")).json()
    assert got["whatsapp_status"] == "skipped"
    no_phone = await cashier.post("/api/v1/bills", json={
        "items": [{"dish_id": dishes["Masala Fries"], "quantity": 1}], "payment_mode": "cash",
        "idempotency_key": key()})
    assert no_phone.json()["whatsapp_status"] is None
    r = await cashier.post(f"/api/v1/bills/{no_phone.json()['id']}/send-whatsapp")
    assert r.status_code == 422 and r.json()["error"]["code"] == "NO_PHONE"
