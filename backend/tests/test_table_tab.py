"""One table session = one tab = one invoice: guest and waiter orders on a table are billed together, never in
parts, and not while dishes are still in the kitchen. A new order after payment starts the next session."""
import asyncio

from tests.test_orders import _with_portions, key


async def _order(client, url, burger, qty=1, table_id=None):
    body = {"items": [{"dish_id": burger, "quantity": qty}], "idempotency_key": key()}
    if table_id:
        body["table_id"] = table_id
    r = await client.post(url, json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def _ready(kitchen, oid):
    for s in ("cooking", "ready"):
        assert (await kitchen.patch(f"/api/v1/orders/{oid}/status", json={"status": s})).status_code == 200


def _bill(order_ids, table_id=None, items=None):
    body = {"order_ids": order_ids, "payment_mode": "cash", "idempotency_key": key()}
    if table_id:
        body["table_id"] = table_id
    if items:
        body["items"] = items
    return body


async def test_guest_and_waiter_orders_merge_into_one_invoice(world, login, anon):
    m, dishes, burger, table_id, token = await _with_portions(login)
    waiter, kitchen, cashier = await login("A", "waiter"), await login("A", "kitchen"), await login("A", "cashier")
    guest_url = f"/api/v1/public/{world.slugs['A']}/t/{token}/orders"
    g = await _order(anon, guest_url, burger)                         # guest starts the tab
    w = await _order(waiter, "/api/v1/orders", burger, 2, table_id)  # waiter adds a second round
    for o in (g, w):
        await _ready(kitchen, o["id"])

    tab = (await cashier.get(f"/api/v1/orders/table/{table_id}")).json()
    assert {o["id"] for o in tab["orders"]} == {g["id"], w["id"]} and tab["billable_total"] == "540.00"

    # part of the tab is refused: the guest's round would end up on a second invoice
    r = await cashier.post("/api/v1/bills", json=_bill([w["id"]]))
    assert r.status_code == 409 and r.json()["error"]["code"] == "TAB_INCOMPLETE"
    # counter extras on the table without its orders are refused too
    r = await cashier.post("/api/v1/bills", json={**_bill([], table_id, [{"dish_id": dishes["Fresh Lime Soda"],
                                                                          "quantity": 1}]), "order_ids": []})
    assert r.status_code == 409 and r.json()["error"]["code"] == "TAB_INCOMPLETE"

    bill = (await cashier.post("/api/v1/bills", json=_bill([g["id"], w["id"]], table_id))).json()
    assert bill["total"] == "540.00" and len(bill["lines"]) == 2
    assert (await cashier.get(f"/api/v1/orders/table/{table_id}")).json()["orders"] == []  # tab closed

    # the next guest at the table starts a new session and a new invoice
    nxt = await _order(anon, guest_url, burger)
    await _ready(kitchen, nxt["id"])
    bill2 = (await cashier.post("/api/v1/bills", json=_bill([nxt["id"]]))).json()
    assert bill2["number"] != bill["number"] and bill2["total"] == "180.00"


async def test_no_bill_while_dishes_are_in_the_kitchen(world, login, anon):
    m, dishes, burger, table_id, token = await _with_portions(login)
    waiter, kitchen, cashier = await login("A", "waiter"), await login("A", "kitchen"), await login("A", "cashier")
    first = await _order(waiter, "/api/v1/orders", burger, 1, table_id)
    await _ready(kitchen, first["id"])
    second = await _order(waiter, "/api/v1/orders", burger, 1, table_id)  # still pending

    r = await cashier.post("/api/v1/bills", json=_bill([first["id"]]))
    assert r.status_code == 409 and r.json()["error"]["code"] == "ORDERS_IN_KITCHEN"
    assert "1 order(s)" in r.json()["error"]["message"]
    # nothing was paid by the refused attempt
    assert {o["status"] for o in (await cashier.get(f"/api/v1/orders/table/{table_id}")).json()["orders"]} \
        == {"ready", "pending"}

    # cancelling the pending round (or waiting until it is ready) unblocks the bill
    body = {"status": "cancelled", "reason": "changed mind"}
    r = await waiter.patch(f"/api/v1/orders/{second['id']}/status", json=body)
    assert r.status_code == 200
    r = await cashier.post("/api/v1/bills", json=_bill([first["id"]]))
    assert r.status_code == 201 and r.json()["total"] == "180.00"


async def test_order_racing_the_payment_never_splits_the_tab(world, login):
    """A waiter adds a round while the cashier pays: either the round is in the kitchen first (bill refused) or
    the bill commits first (the round starts the next tab). Never a paid bill that silently left a round out."""
    m, dishes, burger, table_id, _ = await _with_portions(login)
    waiter, kitchen, cashier = await login("A", "waiter"), await login("A", "kitchen"), await login("A", "cashier")
    first = await _order(waiter, "/api/v1/orders", burger, 1, table_id)
    await _ready(kitchen, first["id"])

    pay, add = await asyncio.gather(
        cashier.post("/api/v1/bills", json=_bill([first["id"]])),
        waiter.post("/api/v1/orders", json={"table_id": table_id, "idempotency_key": key(),
                                            "items": [{"dish_id": burger, "quantity": 1}]}),
    )
    assert add.status_code == 201
    if pay.status_code == 201:  # bill first: the new round is the only thing on the open tab
        tab = (await cashier.get(f"/api/v1/orders/table/{table_id}")).json()["orders"]
        assert [o["id"] for o in tab] == [add.json()["id"]] and tab[0]["status"] == "pending"
    else:                       # round first: the bill waits for it
        assert pay.status_code == 409 and pay.json()["error"]["code"] == "ORDERS_IN_KITCHEN"
