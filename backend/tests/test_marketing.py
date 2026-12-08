"""CRM cohorts with a configurable threshold, WhatsApp campaigns (consent, quiet hours, 7-day cap) and the
owner's multi-location overview (blueprint v3 §2, §4)."""
import uuid
from datetime import UTC, datetime, timedelta

from app.services import campaign_service
from app.utils.time import today_ist
from tests.test_billing_inventory import setup_sample
from tests.test_orders import fake_whatsapp  # noqa: F401 - fixture


def key() -> str:
    return uuid.uuid4().hex


async def _visits(login, plan: dict[str, int], consent: set[str] = frozenset()):
    """plan: phone -> number of bills (Masala Fries 110.00 each)."""
    m, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    for phone, n in plan.items():
        for _ in range(n):
            r = await c.post("/api/v1/bills", json={
                "items": [{"dish_id": dishes["Masala Fries"], "quantity": 1}], "payment_mode": "cash",
                "customer_phone": phone, "whatsapp_consent": phone in consent, "idempotency_key": key()})
            assert r.status_code == 201, r.text
    return m, dishes


async def test_cohorts_grouped_with_revenue_and_threshold(world, login):
    m, _ = await _visits(login, {"9800000001": 1, "9800000002": 1, "9800000003": 2, "9800000004": 3})
    r = (await m.get("/api/v1/crm/cohorts")).json()
    by = {c["key"]: c for c in r["cohorts"]}
    assert r["frequent_min"] == 3
    assert (by["one_time"]["customers"], by["one_time"]["revenue"]) == (2, "220.00")
    assert (by["repeat"]["customers"], by["repeat"]["revenue"], by["repeat"]["label"]) == (
        1, "220.00", "Repeat customers (2-2 visits)")
    assert (by["frequent"]["customers"], by["frequent"]["revenue"], by["frequent"]["average_spend"]) == (
        1, "330.00", "330.00")
    assert by["lapsed"]["customers"] == 0

    # manager changes the threshold: 2+ visits is now frequent
    assert (await m.put("/api/v1/crm/settings", json={"frequent_min": 2})).status_code == 204
    by = {c["key"]: c for c in (await m.get("/api/v1/crm/cohorts")).json()["cohorts"]}
    assert by["frequent"]["customers"] == 2 and by["repeat"]["customers"] == 0
    assert (await m.put("/api/v1/crm/settings", json={"frequent_min": 1})).status_code == 422

    # a future period: everyone visited before it -> lapsed
    tomorrow = (today_ist() + timedelta(days=1)).isoformat()
    by = {c["key"]: c for c in (await m.get("/api/v1/crm/cohorts",
                                            params={"start": tomorrow, "end": tomorrow})).json()["cohorts"]}
    assert by["lapsed"]["customers"] == 4 and by["one_time"]["customers"] == 0


async def test_campaign_consent_quiet_hours_and_frequency_cap(world, login, monkeypatch, fake_whatsapp):  # noqa: F811
    m, _ = await _visits(login, {"9800000001": 3, "9800000002": 3, "9800000003": 1},
                         consent={"9800000001", "9800000003"})
    noon_ist = datetime.now(UTC).replace(hour=6, minute=30)
    monkeypatch.setattr(campaign_service, "_now", lambda: noon_ist)

    r = await m.post("/api/v1/campaigns", json={
        "name": "Thank you", "cohort": "frequent", "message": "20% off this weekend!",
        "media_url": "https://example.com/offer.jpg", "media_type": "image"})
    assert r.status_code == 201, r.text
    camp = r.json()
    assert camp["status"] == "draft" and camp["audience"] == {
        "cohort_size": 2, "reachable": 1, "not_consented_or_recently_messaged": 1}

    # quiet hours: 10 pm IST
    monkeypatch.setattr(campaign_service, "_now", lambda: noon_ist.replace(hour=16, minute=30))
    r = await m.post(f"/api/v1/campaigns/{camp['id']}/send")
    assert r.status_code == 409 and r.json()["error"]["code"] == "QUIET_HOURS"
    monkeypatch.setattr(campaign_service, "_now", lambda: noon_ist)

    fake_whatsapp.clear()  # drop the bill PDFs sent above
    r = await m.post(f"/api/v1/campaigns/{camp['id']}/send")
    assert r.status_code == 200, r.text
    assert [p["to"] for p in fake_whatsapp] == ["919800000001"]  # only the consented frequent diner
    assert fake_whatsapp[0]["image"] == {"link": "https://example.com/offer.jpg", "caption": "20% off this weekend!"}
    done = (await m.get(f"/api/v1/campaigns/{camp['id']}")).json()
    assert done["status"] == "sent" and done["results"]["sent"] == 1
    assert (await m.post(f"/api/v1/campaigns/{camp['id']}/send")).json()["error"]["code"] == "ALREADY_SENT"

    # 7-day cap: the same customer cannot be messaged again this week
    again = (await m.post("/api/v1/campaigns", json={"name": "Again", "cohort": "all", "message": "hi"})).json()
    assert again["audience"]["reachable"] == 1  # only 9800000003 (consented, not messaged yet)
    await m.post(f"/api/v1/campaigns/{again['id']}/send")
    assert [p["to"] for p in fake_whatsapp] == ["919800000001", "919800000003"]
    third = (await m.post("/api/v1/campaigns", json={"name": "Third", "cohort": "all", "message": "hi"})).json()
    r = await m.post(f"/api/v1/campaigns/{third['id']}/send")
    assert r.status_code == 422 and r.json()["error"]["code"] == "NO_AUDIENCE"

    r = await m.post("/api/v1/campaigns", json={"name": "Bad", "cohort": "all", "message": "hi",
                                               "media_url": "https://example.com/x.pdf"})
    assert r.status_code == 422


async def test_owner_overview_consolidates_owned_locations(world, login):
    await _visits(login, {"9800000001": 2})
    # A's sub-owner sees only A
    r = (await (await login("A", "owner")).get("/api/v1/dashboard/owner")).json()
    assert [loc["name"] for loc in r["locations"]] == ["Restaurant A"]
    assert r["total"]["revenue"] == "220.00" and r["total"]["bills"] == 2

    # the chain's master owner sees both locations and a combined total
    owner = await login("A", "master")
    b = await login("B", "manager")
    await b.post("/api/v1/menu/sample")
    dish = (await b.get("/api/v1/menu/dishes")).json()[0]
    await b.post("/api/v1/bills", json={"items": [{"dish_id": dish["id"], "quantity": 1}], "payment_mode": "cash",
                                        "idempotency_key": key()})
    r = (await owner.get("/api/v1/dashboard/owner")).json()
    assert [loc["name"] for loc in r["locations"]] == ["Restaurant A", "Restaurant B"]
    assert r["locations"][0]["current"] is True and r["locations"][1]["current"] is False
    assert r["total"]["bills"] == 3
    # B's own owner sees only B
    rb = (await (await login("B", "owner")).get("/api/v1/dashboard/owner")).json()
    assert [loc["name"] for loc in rb["locations"]] == ["Restaurant B"]
