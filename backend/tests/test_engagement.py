"""Module 3 review requests, Module 4 loyalty tiers, Module 5 data hygiene."""
import json
import uuid

import psycopg

from app.services import engagement_service
from tests.conftest import SYNC_DSN
from tests.test_billing_inventory import setup_sample
from tests.test_orders import fake_whatsapp  # noqa: F401 - fixture

REVIEW = "https://g.page/r/CabcDEF123/review"
BASE = {"review_url": None, "review_enabled": False, "loyalty_enabled": False}


async def _sell(c, dishes, phone, consent=False, name=None):
    body = {"items": [{"dish_id": dishes["Masala Fries"], "quantity": 1}], "payment_mode": "cash",
            "customer_phone": phone, "whatsapp_consent": consent, "idempotency_key": uuid.uuid4().hex}
    if name:
        body["customer_name"] = name
    r = await c.post("/api/v1/bills", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def _settings(m, **change):
    cur = (await m.get("/api/v1/crm/engagement")).json()
    body = {k: v for k, v in cur.items() if k not in (
        "hygiene_last_sweep_at", "hygiene_next_sweep_at", "review_preview", "whatsapp_configured")}
    r = await m.put("/api/v1/crm/engagement", json={**body, **change})
    return r


def _kinds(sent):
    return [("text" if m.get("type") == "text" else m.get("type")) for m in sent]


# ---------- Module 3: review requests ----------

async def test_review_request_after_sale(world, login, fake_whatsapp):  # noqa: F811
    m, dishes = await setup_sample(login)
    r = await _settings(m, review_enabled=True, review_url=REVIEW)
    assert r.status_code == 200 and r.json()["review_url"] == REVIEW and REVIEW in r.json()["review_preview"]
    c = await login("A", "cashier")
    fake_whatsapp.clear()
    bill = await _sell(c, dishes, "9811111111", name="Priya")
    assert [m.get("type") for m in fake_whatsapp] == ["document", "text"]  # bill PDF, then the review request
    review = fake_whatsapp[1]["text"]["body"]
    assert REVIEW in review and "photo" in review and "Priya" in review
    assert bill["bill_no"] not in review and bill["total"] not in review  # no bill data in it
    # once per 30 days per customer
    await _sell(c, dishes, "9811111111")
    assert [m.get("type") for m in fake_whatsapp] == ["document", "text", "document"]
    # the cashier feed stays bills-only
    assert {r["phone"] for r in (await c.get("/api/v1/bills/whatsapp-feed")).json()} == {"9811111111"}
    assert len((await c.get("/api/v1/bills/whatsapp-feed")).json()) == 2


async def test_no_review_request_after_opt_out_or_when_off(world, login, fake_whatsapp):  # noqa: F811
    m, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    fake_whatsapp.clear()
    await _sell(c, dishes, "9822222222", consent=True)
    assert [x.get("type") for x in fake_whatsapp] == ["document"]  # requests are off by default
    await _settings(m, review_enabled=True, review_url=REVIEW)
    cust = next(x for x in (await m.get("/api/v1/customers")).json() if x["phone"] == "9822222222")
    await m.patch(f"/api/v1/customers/{cust['id']}/consent", json={"opt_in": False, "wording_shown": "Reply STOP"})
    fake_whatsapp.clear()
    await _sell(c, dishes, "9822222222")
    assert [x.get("type") for x in fake_whatsapp] == ["document"]


async def test_review_settings_validation(world, login):
    m = await login("A", "manager")
    for url in ("http://g.page/r/x", "https://evil.example.com/review", "https://g.page.evil.com/x"):
        assert (await _settings(m, review_url=url)).status_code == 422
    assert (await _settings(m, review_enabled=True, review_url=None)).status_code == 422
    assert (await _settings(m, review_url="https://search.google.com/local/writereview?placeid=X")).status_code == 200
    for role in ("waiter", "kitchen", "cashier", "owner"):
        c = await login("A", role)
        assert (await c.put("/api/v1/crm/engagement", json=BASE)).status_code == 403
    assert (await (await login("A", "owner")).get("/api/v1/crm/engagement")).status_code == 200


# ---------- Module 4: loyalty tiers ----------

async def test_tier_advancement_rewards(world, login, fake_whatsapp):  # noqa: F811
    m, dishes = await setup_sample(login)
    r = await _settings(m, loyalty_enabled=True, regular_min_visits=2, elite_min_visits=3, regular_label="Silver",
                        elite_label="Gold", regular_advance_message="Hi {name}, you are now {tier}! Free dessert.",
                        elite_advance_message="{name}, welcome to {tier}: 10% off always.",
                        elite_maintain_message="Still {tier}! Thanks {name}.")
    assert r.status_code == 200, r.text
    c = await login("A", "cashier")
    fake_whatsapp.clear()

    def rewards():
        return [x["text"]["body"] for x in fake_whatsapp if x.get("type") == "text"]

    await _sell(c, dishes, "9833333333", consent=True, name="Ravi")
    assert rewards() == []  # member
    await _sell(c, dishes, "9833333333")
    assert rewards() == ["Restaurant A: Hi Ravi, you are now Silver! Free dessert."] or \
        rewards()[0].endswith("Hi Ravi, you are now Silver! Free dessert.")
    await _sell(c, dishes, "9833333333")
    assert rewards()[-1].endswith("Ravi, welcome to Gold: 10% off always.")
    await _sell(c, dishes, "9833333333")
    assert len(rewards()) == 2  # maintained, but the last reward was just now

    # no consent -> tier tracked, nothing sent
    for _ in range(2):
        await _sell(c, dishes, "9844444444")
    assert len(rewards()) == 2
    ov = (await m.get("/api/v1/crm/loyalty")).json()
    tiers = {x["phone"]: (x["tier"], x["stored_tier"], x["visits"]) for x in ov["customers"]}
    assert tiers["9833333333"] == ("elite", "elite", 4) and tiers["9844444444"] == ("regular", "regular", 2)
    assert ov["labels"]["elite"] == "Gold" and ov["rewards_sent_30d"] == 2
    # payload separation: loyalty messages never carry bill data and never reach the cashier feed
    assert all("Rs." not in t for t in rewards())
    assert all(r["phone"] in ("9833333333", "9844444444") for r in (await c.get("/api/v1/bills/whatsapp-feed")).json())
    feed_kinds = {json.dumps(x) for x in (await c.get("/api/v1/bills/whatsapp-feed")).json()}
    assert not any("Gold" in k for k in feed_kinds)


async def test_top_decile_decides_the_elite_tier(world, login, fake_whatsapp):  # noqa: F811
    m, dishes = await setup_sample(login)
    await _settings(m, regular_min_visits=2, elite_min_visits=3)
    c = await login("A", "cashier")
    for i in range(9):
        await _sell(c, dishes, f"97000000{i:02d}")
    for _ in range(5):
        await _sell(c, dishes, "9855555555")
    for _ in range(4):
        await _sell(c, dishes, "9866666666")
    ov = (await m.get("/api/v1/crm/loyalty")).json()
    # 11 customers: visits [1 x9, 4, 5] -> 90th percentile = 4 -> both top customers are in the top decile
    assert ov["top_decile_visits"] == 4 and ov["elite_needs"] == 4
    assert ov["counts"] == {"member": 9, "regular": 0, "elite": 2}
    # with more regulars the bar rises above the minimum
    for i in range(3):
        for _ in range(3):
            await _sell(c, dishes, f"98100000{i:02d}")
    ov = (await m.get("/api/v1/crm/loyalty")).json()
    assert ov["elite_needs"] >= 4 and ov["counts"]["regular"] == 3
    assert (await (await login("A", "waiter")).get("/api/v1/crm/loyalty")).status_code == 403
    assert (await (await login("B", "manager")).get("/api/v1/crm/loyalty")).json()["customers"] == []


async def test_tier_rules_validation(world, login):
    m = await login("A", "manager")
    assert (await _settings(m, regular_min_visits=4, elite_min_visits=4)).status_code == 422
    assert (await _settings(m, loyalty_window_days=10)).status_code == 422


# ---------- Module 5: data hygiene ----------

def _age(phone: str, months: int):
    with psycopg.connect(SYNC_DSN, autocommit=True) as conn:
        conn.execute("UPDATE customers SET last_visit = now() - make_interval(months => %s),"
                     " first_visit = now() - make_interval(months => %s), created_at = now() - make_interval("
                     "months => %s) WHERE phone = %s", (months, months, months, phone))


async def test_hygiene_sweep_flags_and_unflags(world, login):
    m, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    await _sell(c, dishes, "9900000001")                 # 1 visit, 4 months ago -> flagged
    await _sell(c, dishes, "9900000002")                 # 1 visit, recent -> kept
    for _ in range(2):
        await _sell(c, dishes, "9900000003")             # 2 visits, old -> kept (more than 1 visit)
    _age("9900000001", 4)
    _age("9900000003", 4)
    assert (await m.post("/api/v1/crm/hygiene/sweep")).json() == {"flagged": 1, "cleared": 0}
    h = (await m.get("/api/v1/crm/hygiene")).json()
    assert [x["phone"] for x in h["flagged"]] == ["9900000001"] and h["last_sweep_at"] and h["next_sweep_at"]
    # a 5-month window: the 4-month-old customer is no longer stale
    assert (await _settings(m, hygiene_window_months=5)).status_code == 200
    assert (await m.post("/api/v1/crm/hygiene/sweep")).json() == {"flagged": 0, "cleared": 1}
    # 2 visits allowed: both old customers flagged
    await _settings(m, hygiene_window_months=3, hygiene_max_visits=2)
    assert (await m.post("/api/v1/crm/hygiene/sweep")).json() == {"flagged": 2, "cleared": 0}
    for bad in ({"hygiene_window_months": 2}, {"hygiene_window_months": 6}, {"hygiene_sweep_days": 3}):
        assert (await _settings(m, **bad)).status_code == 422
    for role in ("waiter", "kitchen", "cashier", "owner"):
        x = await login("A", role)
        assert (await x.get("/api/v1/crm/hygiene")).status_code == 403
        assert (await x.post("/api/v1/crm/hygiene/purge", json={"all_flagged": True})).status_code == 403


async def test_purge_cascades_but_keeps_bills(world, login, fake_whatsapp):  # noqa: F811
    m, dishes = await setup_sample(login)
    await _settings(m, review_enabled=True, review_url=REVIEW)
    c = await login("A", "cashier")
    bill = await _sell(c, dishes, "9900000011", consent=True, name="Old Customer")
    await _sell(c, dishes, "9900000012")
    camp = await m.post("/api/v1/campaigns", json={"name": "Offer", "cohort": "all", "message": "Hi"})
    assert camp.status_code == 201
    _age("9900000011", 4)
    await m.post("/api/v1/crm/hygiene/sweep")
    [flagged] = (await m.get("/api/v1/crm/hygiene")).json()["flagged"]
    # another restaurant cannot purge it
    bm = await login("B", "manager")
    assert (await bm.post("/api/v1/crm/hygiene/purge", json={"customer_ids": [flagged["id"]]})).status_code == 404
    r = await m.post("/api/v1/crm/hygiene/purge", json={"customer_ids": [flagged["id"]]})
    assert r.json() == {"purged": 1}

    with psycopg.connect(SYNC_DSN) as conn:
        def one(sql, *a):
            return conn.execute(sql, a).fetchone()[0]
        assert one("SELECT count(*) FROM customers WHERE phone = '9900000011'") == 0
        assert one("SELECT count(*) FROM consent_events WHERE customer_id = %s", flagged["id"]) == 0
        assert one("SELECT count(*) FROM whatsapp_messages WHERE phone = '9900000011'") == 0
        assert one("SELECT count(*) FROM whatsapp_messages WHERE kind IN ('review','campaign','loyalty')"
                   " AND customer_id IS NULL AND phone = ''") == 0
        # the bill and its amount stay, without phone or name
        assert one("SELECT total_paise FROM bills WHERE id = %s", bill["id"]) > 0
        assert one("SELECT coalesce(customer_phone, '') || coalesce(customer_name, '') FROM bills WHERE id = %s",
                   bill["id"]) == ""
        assert one("SELECT count(*) FROM audit_log WHERE action = 'customer.purged'") == 1
        assert one("SELECT detail::text FROM audit_log WHERE action = 'customer.purged'").find("99000") == -1
    assert "9900000011" not in (await c.get("/api/v1/bills/whatsapp-feed")).text
    assert [x["phone"] for x in (await m.get("/api/v1/customers")).json()] == ["9900000012"]
    assert (await m.post("/api/v1/crm/hygiene/purge", json={"customer_ids": [flagged["id"]]})).status_code == 404


async def test_purge_all_flagged_and_scheduled_sweep(world, login):
    m, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    for ph in ("9900000021", "9900000022", "9900000023"):
        await _sell(c, dishes, ph)
    _age("9900000021", 4)
    _age("9900000022", 6)
    assert await engagement_service.run_due_sweeps() >= 2  # restaurants never swept are due
    assert await engagement_service.run_due_sweeps() == 0  # not due again until sweep_days pass
    assert len((await m.get("/api/v1/crm/hygiene")).json()["flagged"]) == 2
    assert (await m.post("/api/v1/crm/hygiene/purge", json={"all_flagged": True})).json() == {"purged": 2}
    assert [x["phone"] for x in (await m.get("/api/v1/customers")).json()] == ["9900000023"]
