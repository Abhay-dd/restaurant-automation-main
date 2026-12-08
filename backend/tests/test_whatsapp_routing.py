"""WhatsApp routing (FDE directive): Meta webhooks (signed) update delivery status; bill summaries go only to the
cashier interface; managers dispatch directives to staff chosen by conditions; payloads never cross pipelines."""
import hashlib
import hmac
import json
import uuid

import psycopg
import pytest

from app.config import settings
from tests.conftest import SYNC_DSN
from tests.test_billing_inventory import setup_sample
from tests.test_orders import fake_whatsapp  # noqa: F401 - fixture

SECRET = "test-app-secret"


def signed(payload: dict) -> tuple[bytes, dict]:
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    return body, {"x-hub-signature-256": sig, "content-type": "application/json"}


def receipt(mid: str, status: str, number: str = "123", **extra) -> dict:
    return {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": number}, "statuses": [{"id": mid, "status": status, **extra}]}}]}]}


async def _bill_with_phone(login, phone="9811111111"):
    _, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    r = await c.post("/api/v1/bills", json={"items": [{"dish_id": dishes["Masala Fries"], "quantity": 1}],
                                            "payment_mode": "cash", "customer_phone": phone,
                                            "idempotency_key": uuid.uuid4().hex})
    return c, r.json()


async def _feed(c):
    return (await c.get("/api/v1/bills/whatsapp-feed")).json()


# ---------- webhooks ----------

async def test_webhook_verification_handshake(anon, monkeypatch):
    url = "/api/v1/webhooks/whatsapp"
    q = {"hub.mode": "subscribe", "hub.verify_token": "my-verify", "hub.challenge": "12345"}
    assert (await anon.get(url, params=q)).status_code == 403  # not configured
    monkeypatch.setattr(settings, "WHATSAPP_VERIFY_TOKEN", "my-verify")
    r = await anon.get(url, params=q)
    assert r.status_code == 200 and r.text == "12345"
    assert (await anon.get(url, params={**q, "hub.verify_token": "wrong"})).status_code == 403


async def test_webhook_signature_required(world, anon, monkeypatch):
    body, headers = signed(receipt("wamid.x", "delivered"))
    url = "/api/v1/webhooks/whatsapp"
    assert (await anon.post(url, content=body, headers=headers)).status_code == 401  # no secret configured
    monkeypatch.setattr(settings, "WHATSAPP_APP_SECRET", SECRET)
    bad = {**headers, "x-hub-signature-256": "sha256=" + "0" * 64}
    assert (await anon.post(url, content=body, headers=bad)).status_code == 401
    assert (await anon.post(url, content=body, headers={"content-type": "application/json"})).status_code == 401
    assert (await anon.post(url, content=body + b" ", headers=headers)).status_code == 401  # body tampered
    assert (await anon.post(url, content=body, headers=headers)).json() == {"updated": 0, "ignored": 1}


async def test_receipts_move_bill_status_forward_only(world, login, anon, monkeypatch, fake_whatsapp):  # noqa: F811
    monkeypatch.setattr(settings, "WHATSAPP_APP_SECRET", SECRET)
    c, bill = await _bill_with_phone(login)
    [row] = await _feed(c)
    assert row["status"] == "sent" and row["bill_no"] == bill["bill_no"] and row["total"] == bill["total"]
    mid = "wamid.1"  # the fake Meta id of the first message sent

    async def post(payload):
        body, headers = signed(payload)
        return (await anon.post("/api/v1/webhooks/whatsapp", content=body, headers=headers)).json()

    assert await post(receipt(mid, "delivered")) == {"updated": 1, "ignored": 0}
    assert (await _feed(c))[0]["status"] == "delivered"
    assert await post(receipt(mid, "read")) == {"updated": 1, "ignored": 0}
    assert await post(receipt(mid, "delivered")) == {"updated": 0, "ignored": 1}  # late, out of order
    assert await post(receipt(mid, "failed", errors=[{"title": "x"}])) == {"updated": 0, "ignored": 1}
    assert await post(receipt(mid, "delivered", number="999")) == {"updated": 0, "ignored": 1}  # other number
    row = (await _feed(c))[0]
    assert row["status"] == "read" and row["status_updated_at"]
    # the bill itself shows the live status too
    assert (await c.get(f"/api/v1/bills/{bill['id']}")).json()["whatsapp_status"] == "read"


async def test_failed_receipt_shows_reason(world, login, anon, monkeypatch, fake_whatsapp):  # noqa: F811
    monkeypatch.setattr(settings, "WHATSAPP_APP_SECRET", SECRET)
    c, _ = await _bill_with_phone(login)
    body, headers = signed(receipt("wamid.1", "failed", errors=[{"code": 131026, "title": "Message undeliverable"}]))
    await anon.post("/api/v1/webhooks/whatsapp", content=body, headers=headers)
    row = (await _feed(c))[0]
    assert row["status"] == "failed" and "undeliverable" in row["error"]


# ---------- cashier feed: bill pipeline only ----------

async def test_cashier_feed_has_bills_only_and_is_role_and_tenant_scoped(world, login, fake_whatsapp):  # noqa: F811
    c, bill = await _bill_with_phone(login)
    m = await login("A", "manager")
    await m.patch(f"/api/v1/staff/{world.users[('A', 'cashier')]}/duty", json={"on_duty": True})
    d = await m.post("/api/v1/directives", json={"message": "Count the cash drawer", "target_roles": ["cashier"]})
    assert d.status_code == 201
    camp = (await m.post("/api/v1/campaigns", json={"name": "Offer", "cohort": "all", "message": "SECRET-OFFER"}))
    assert camp.status_code == 201
    feed = await _feed(c)
    assert [r["bill_id"] for r in feed] == [bill["id"]]
    assert "Count the cash drawer" not in json.dumps(feed) and "SECRET-OFFER" not in json.dumps(feed)
    for role in ("waiter", "kitchen", "owner"):
        assert (await (await login("A", role)).get("/api/v1/bills/whatsapp-feed")).status_code == 403
    assert await _feed(m) == feed  # the manager also runs the POS
    assert await _feed(await login("B", "cashier")) == []  # another restaurant sees nothing


# ---------- manager directives ----------

async def test_directive_conditions_whatsapp_and_private_inbox(world, login, fake_whatsapp):  # noqa: F811
    m = await login("A", "manager")
    kitchen_id, waiter_id = world.users[("A", "kitchen")], world.users[("A", "waiter")]
    await m.patch(f"/api/v1/staff/{kitchen_id}/duty", json={"on_duty": True})  # waiter stays off duty

    body = {"message": "Prep 2 kg onions before 6 pm", "priority": "urgent",
            "target_roles": ["kitchen", "waiter"], "on_duty_only": True}
    pre = (await m.post("/api/v1/directives/preview", json=body)).json()
    assert [r["role"] for r in pre["recipients"]] == ["kitchen"] and pre["whatsapp"] == 1
    # named person OR role
    pre2 = (await m.post("/api/v1/directives/preview", json={"message": "x x", "target_roles": ["kitchen"],
                                                             "target_user_ids": [str(waiter_id)]})).json()
    assert sorted(r["role"] for r in pre2["recipients"]) == ["kitchen", "waiter"]

    r = await m.post("/api/v1/directives", json=body)
    assert r.status_code == 201, r.text
    d = r.json()
    assert [(x["role"], x["whatsapp_status"]) for x in d["recipients"]] == [("kitchen", "queued")]
    [msg] = fake_whatsapp
    assert msg["to"] == f"91{world.phones[('A', 'kitchen')]}" and msg["text"]["body"].endswith(
        "URGENT: Prep 2 kg onions before 6 pm")
    assert "bill" not in json.dumps(msg).lower()  # a directive carries no bill data

    kitchen, waiter = await login("A", "kitchen"), await login("A", "waiter")
    inbox = (await kitchen.get("/api/v1/directives/inbox")).json()
    assert [(i["message"], i["priority"], i["acknowledged_at"]) for i in inbox] == [
        ("Prep 2 kg onions before 6 pm", "urgent", None)]
    assert "recipients" not in inbox[0]  # staff never see who else got it
    assert (await waiter.get("/api/v1/directives/inbox")).json() == []
    assert (await waiter.post(f"/api/v1/directives/{d['id']}/ack")).status_code == 404  # not addressed to them
    assert (await kitchen.post(f"/api/v1/directives/{d['id']}/ack")).status_code == 200
    sent = (await m.get("/api/v1/directives")).json()
    assert sent[0]["recipients"][0]["acknowledged_at"] and sent[0]["recipients"][0]["whatsapp_status"] == "sent"


async def test_directive_rules(world, login):
    m = await login("A", "manager")
    r = await m.post("/api/v1/directives", json={"message": "hello", "target_roles": []})
    assert r.status_code == 422 and r.json()["error"]["code"] == "NO_TARGET"
    r = await m.post("/api/v1/directives", json={"message": "hello", "target_roles": ["waiter"], "on_duty_only": True})
    assert r.status_code == 422 and r.json()["error"]["code"] == "NO_RECIPIENTS"  # nobody on duty
    for other in (world.users[("B", "waiter")], world.users[("A", "manager")], world.users[("A", "owner")]):
        r = await m.post("/api/v1/directives/preview", json={"message": "hi", "target_user_ids": [str(other)]})
        assert r.status_code == 404  # other restaurant / not floor staff: never revealed
    assert (await m.post("/api/v1/directives", json={"message": "hi", "target_roles": ["manager"]})).status_code == 422
    r = await m.post("/api/v1/directives", json={"message": "No WhatsApp", "target_roles": ["waiter"],
                                                 "send_whatsapp": False})
    assert r.status_code == 201 and r.json()["recipients"][0]["whatsapp_status"] is None
    for role in ("waiter", "kitchen", "cashier", "owner"):
        c = await login("A", role)
        r = await c.post("/api/v1/directives", json={"message": "hi", "target_roles": ["waiter"]})
        assert r.status_code == 403
        assert (await c.get("/api/v1/directives")).status_code == 403
    # B's manager never sees A's directives, and B's staff inbox is empty
    assert (await (await login("B", "manager")).get("/api/v1/directives")).json() == []
    assert (await (await login("B", "waiter")).get("/api/v1/directives/inbox")).json() == []


async def test_database_keeps_pipelines_apart(world, login, fake_whatsapp):  # noqa: F811
    """A message row can belong to exactly one pipeline: the database refuses a directive row pointing at a bill."""
    _, bill = await _bill_with_phone(login)
    with psycopg.connect(SYNC_DSN, autocommit=True) as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "INSERT INTO whatsapp_messages (id, restaurant_id, kind, bill_id, phone, status)"
                " VALUES (gen_random_uuid(), %s, 'directive', %s, '9800000000', 'queued')",
                (world.restaurants["A"], bill["id"]))
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("UPDATE whatsapp_messages SET status = 'opened'")
