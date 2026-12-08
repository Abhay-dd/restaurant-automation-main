"""WhatsApp key health: Meta rejecting the key (during a send or a re-check) pauses every WhatsApp send of the
chain and raises an alert; a passing re-check or a new key resumes sending. Payments are never affected."""
import uuid
from datetime import timedelta

import psycopg
import pytest

from app.db import SessionLocal
from app.services import whatsapp_config_service, whatsapp_service
from app.utils.time import now_utc
from tests.conftest import SYNC_DSN, configure_whatsapp
from tests.test_billing_inventory import setup_sample
from tests.test_whatsapp_config import KEY, fake_meta

TOKEN = "test-token-0000000000001234"


class Resp:
    def __init__(self, code: int, body: dict):
        self.status_code, self._body, self.text = code, body, str(body)

    def json(self):
        return self._body


@pytest.fixture
def meta_send(world, monkeypatch):
    """Fake Meta send endpoint; set `state["answer"]` to control the reply. Records every call."""
    state = {"answer": Resp(200, {"messages": [{"id": "wamid.1"}]}), "calls": []}

    async def _post(url, headers, payload):
        state["calls"].append(payload)
        return state["answer"]

    configure_whatsapp(world.group_id, token=TOKEN)
    monkeypatch.setattr(whatsapp_service, "_post", _post)
    return state


REVOKED = Resp(401, {"error": {"code": 190, "message": "Error validating access token: session expired"}})


async def _pay(client, dish, phone="9811111111"):
    r = await client.post("/api/v1/bills", json={"items": [{"dish_id": dish, "quantity": 1}], "payment_mode": "cash",
                                                 "customer_phone": phone, "idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 201, r.text  # hard rule 10: the payment always completes
    return r.json()


def _db(sql: str, *args):
    with psycopg.connect(SYNC_DSN, autocommit=True) as conn:
        cur = conn.execute(sql, args)
        return cur.fetchall() if cur.description else []


async def test_revoked_key_on_send_pauses_the_chain_and_alerts(world, login, meta_send):
    _, dishes = await setup_sample(login)
    cashier = await login("A", "cashier")
    meta_send["answer"] = REVOKED
    await _pay(cashier, dishes["Masala Fries"])
    assert len(meta_send["calls"]) == 1
    (health, reason), = _db("SELECT health, failure_reason FROM whatsapp_configs")
    assert health == "failing" and "190" not in reason and "session expired" in reason

    # the next send (any restaurant of the chain) is skipped without calling Meta
    meta_send["answer"] = Resp(200, {"messages": [{"id": "wamid.2"}]})
    b_manager = await login("B", "manager")
    await b_manager.post("/api/v1/menu/sample")
    await _pay(await login("B", "cashier"), (await b_manager.get("/api/v1/menu/dishes")).json()[0]["id"])
    assert len(meta_send["calls"]) == 1
    statuses = _db("SELECT status, error FROM whatsapp_messages ORDER BY created_at")
    assert statuses[0][0] == "failed" and statuses[1][0] == "skipped" and "paused" in statuses[1][1]

    # one audit row for the change, none per message
    actions = [a for a, in _db("SELECT action FROM audit_log WHERE entity = 'whatsapp_config'")]
    assert actions == ["whatsapp.key_failing"]

    # alerts: managers / owners see the state, the super admin sees the chain in the alert list
    cfg = (await (await login("A", "manager")).get("/api/v1/whatsapp/config")).json()
    assert cfg["health"] == "failing" and cfg["failing_since"] and "session expired" in cfg["failure_reason"]
    alerts = (await (await login(None, "super_admin")).get("/api/v1/admin/alerts")).json()
    assert [a["name"] for a in alerts] == ["Group G"] and alerts[0]["restaurants"] == ["Restaurant A", "Restaurant B"]
    assert TOKEN not in str(alerts) and TOKEN not in str(cfg)


@pytest.mark.parametrize("role", ["owner", "manager", "waiter", "kitchen", "cashier"])
async def test_alert_list_is_super_admin_only(world, login, role):
    assert (await (await login("A", role)).get("/api/v1/admin/alerts")).status_code == 403


async def test_message_errors_do_not_pause(world, login, meta_send):
    """A bad phone number is the message's problem, not the key's."""
    _, dishes = await setup_sample(login)
    meta_send["answer"] = Resp(400, {"error": {"code": 131026, "message": "Message undeliverable"}})
    await _pay(await login("A", "cashier"), dishes["Masala Fries"])
    assert _db("SELECT health FROM whatsapp_configs") == [("ok",)]


async def test_rest_of_a_batch_is_skipped_after_the_key_fails(world, meta_send):
    meta_send["answer"] = REVOKED
    async with SessionLocal() as db:
        creds = await whatsapp_service.credentials(db, world.restaurants["A"])
    results = [await whatsapp_service.send({"to": f"91980000000{i}"}, creds) for i in range(3)]
    assert len(meta_send["calls"]) == 1  # the campaign / directive loop stops calling Meta at once
    assert [s for s, _, _ in results] == ["failed", "skipped", "skipped"]


async def test_check_now_recovers_and_resumes_sending(world, login, meta_send, monkeypatch):
    fake_meta(monkeypatch)
    _db("UPDATE whatsapp_configs SET health = 'failing', failing_since = now(), failure_reason = 'Meta 401'")
    m = await login("A", "manager")
    r = await m.post("/api/v1/whatsapp/config/check")
    assert r.status_code == 200 and r.json()["health"] == "ok" and r.json()["failure_reason"] is None
    assert r.json()["checked_at"]
    assert [a for a, in _db("SELECT action FROM audit_log WHERE entity = 'whatsapp_config'")] == \
        ["whatsapp.key_recovered"]
    _, dishes = await setup_sample(login)
    await _pay(await login("A", "cashier"), dishes["Masala Fries"])
    assert len(meta_send["calls"]) == 1 and _db("SELECT status FROM whatsapp_messages") == [("sent",)]


async def test_check_now_rejection_pauses(world, login, meta_send, monkeypatch):
    fake_meta(monkeypatch, valid=False)
    r = await (await login("A", "owner")).post("/api/v1/whatsapp/config/check")
    assert r.status_code == 200 and r.json()["health"] == "failing" and "rejected" in r.json()["failure_reason"]
    # a second failing check does not write a second audit row
    await (await login("A", "manager")).post("/api/v1/whatsapp/config/check")
    assert len(_db("SELECT 1 FROM audit_log WHERE action = 'whatsapp.key_failing'")) == 1


async def test_meta_unreachable_is_not_a_verdict(world, login, meta_send, monkeypatch):
    async def _down(url, token, params=None):
        raise OSError("network down")
    monkeypatch.setattr(whatsapp_service, "_get", _down)
    r = (await (await login("A", "manager")).post("/api/v1/whatsapp/config/check")).json()
    assert r["health"] == "ok" and "reach Meta" in r["last_check_error"]


async def test_check_now_without_a_key(world, login):
    r = await (await login("A", "manager")).post("/api/v1/whatsapp/config/check")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_CONFIGURED"


@pytest.mark.parametrize("role", ["waiter", "kitchen", "cashier"])
async def test_check_now_roles(world, login, role):
    assert (await (await login("A", role)).post("/api/v1/whatsapp/config/check")).status_code == 403


async def test_saving_a_new_key_resets_the_pause(world, login, meta_send, monkeypatch):
    fake_meta(monkeypatch)
    _db("UPDATE whatsapp_configs SET health = 'failing', failing_since = now(), failure_reason = 'Meta 401'")
    r = await (await login("A", "manager")).put("/api/v1/whatsapp/config", json={"api_key": KEY})
    body = r.json()
    assert r.status_code == 200 and body["health"] == "ok" and body["failing_since"] is None
    assert body["checks"] == whatsapp_service.CHECKS  # the handshake steps it passed


async def test_scheduled_recheck_only_checks_stale_keys(world, meta_send, monkeypatch):
    calls = fake_meta(monkeypatch)
    assert await whatsapp_config_service.recheck_due() == 1  # never checked -> due
    assert await whatsapp_config_service.recheck_due() == 0  # just checked -> not due
    stale = now_utc() - timedelta(hours=7)
    _db("UPDATE whatsapp_configs SET checked_at = %s", stale)
    assert await whatsapp_config_service.recheck_due() == 1
    assert calls and _db("SELECT health FROM whatsapp_configs") == [("ok",)]


async def test_scheduled_recheck_pauses_a_revoked_key(world, meta_send, monkeypatch):
    fake_meta(monkeypatch, valid=False)
    await whatsapp_config_service.recheck_due()
    assert _db("SELECT health FROM whatsapp_configs") == [("failing",)]
