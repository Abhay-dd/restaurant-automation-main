"""Bills when WhatsApp is down: the cashier screen can ask whether WhatsApp works (and switches to printing),
the customer's phone is still saved on the bill and in the CRM, and the 80 mm receipt PDF is always available."""
import pytest

from tests.conftest import configure_whatsapp
from tests.test_billing_inventory import BILLS, key, setup_sample
from tests.test_whatsapp_health import _db

STATUS = "/api/v1/bills/whatsapp-status"


async def test_status_follows_the_chain_key(world, login):
    c = await login("A", "cashier")
    r = (await c.get(STATUS)).json()
    assert r == {"connected": False, "reason": "WhatsApp is not set up for this restaurant."}

    configure_whatsapp(world.group_id)
    assert (await c.get(STATUS)).json() == {"connected": True, "reason": None}

    _db("UPDATE whatsapp_configs SET health = 'failing', failing_since = now(), failure_reason = 'Meta 401'")
    r = (await c.get(STATUS)).json()
    assert r["connected"] is False and "paused" in r["reason"] and "Meta 401" in r["reason"]
    assert "token" not in str(r).lower() and "1234" not in str(r)  # nothing about the key itself


@pytest.mark.parametrize("role", ["waiter", "kitchen", "owner"])
async def test_status_is_for_billers_only(world, login, role):
    assert (await (await login("A", role)).get(STATUS)).status_code == 403


async def test_phone_saved_and_receipt_printable_while_whatsapp_is_down(world, login):
    m, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    assert (await c.get(STATUS)).json()["connected"] is False
    r = await c.post(BILLS, json={"items": [{"dish_id": dishes["Fresh Lime Soda"], "quantity": 1}],
                                  "payment_mode": "upi", "customer_phone": "98765 43210", "customer_name": "Asha",
                                  "idempotency_key": key()})
    assert r.status_code == 201
    bill = r.json()
    assert bill["customer_phone"] == "9876543210"
    cust = (await m.get("/api/v1/customers")).json()
    assert [x["phone"] for x in cust] == ["9876543210"] and cust[0]["visit_count"] == 1

    pdf = await c.get(f"{BILLS}/{bill['id']}/receipt.pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
