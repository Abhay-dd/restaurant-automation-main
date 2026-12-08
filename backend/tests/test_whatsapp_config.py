"""WhatsApp API Configuration page: one key per chain, checked with Meta, stored encrypted, never shown again;
saved routing rules for directives; the fixed 80 mm receipt."""
import uuid

import psycopg
from pypdf import PdfReader

from app.db import SessionLocal
from app.services import whatsapp_service
from tests.conftest import SYNC_DSN
from tests.test_billing_inventory import setup_sample
from tests.test_orders import fake_whatsapp  # noqa: F401 - fixture

KEY = "EAAGtestkey" + "x" * 40 + "WXYZ"


def fake_meta(monkeypatch, *, valid=True, numbers=({"id": "555", "display_phone_number": "+91 98000 00000",
                                                    "verified_name": "Test Chain"},)):
    calls = []

    class R:
        def __init__(self, code, body):
            self.status_code, self._body = code, body

        def json(self):
            return self._body

    async def _get(url, token, params=None):
        calls.append((url, token))
        if url.endswith("/debug_token"):
            if not valid:
                return R(400, {"error": {"message": "Invalid OAuth access token"}})
            return R(200, {"data": {"is_valid": True, "granular_scopes": [
                {"scope": "whatsapp_business_messaging", "target_ids": ["waba-1"]}]}})
        return R(200, {"data": list(numbers)})

    monkeypatch.setattr(whatsapp_service, "_get", _get)
    return calls


async def test_key_saved_encrypted_and_never_returned(world, login, monkeypatch):
    calls = fake_meta(monkeypatch)
    m = await login("A", "manager")
    assert (await m.get("/api/v1/whatsapp/config")).json()["configured"] is False
    r = await m.put("/api/v1/whatsapp/config", json={"api_key": f"  {KEY}  "})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["configured"] and body["key_hint"] == "••••WXYZ" and body["phone_number_id"] == "555"
    assert body["display_phone_number"] == "+91 98000 00000" and body["updated_by"]
    assert KEY not in r.text and KEY not in (await m.get("/api/v1/whatsapp/config")).text
    assert calls and all(tok == KEY for _, tok in calls)
    with psycopg.connect(SYNC_DSN) as conn:
        blob, = conn.execute("SELECT token_encrypted FROM whatsapp_configs").fetchone()
        audit = conn.execute("SELECT action, detail::text FROM audit_log WHERE entity = 'whatsapp_config'").fetchall()
    assert KEY.encode() not in bytes(blob)  # encrypted at rest
    assert [a for a, _ in audit] == ["whatsapp.key_added"] and all(KEY not in d for _, d in audit)
    # one key for the whole chain: restaurant B (same chain) sees it, and its sends use it
    assert (await (await login("B", "manager")).get("/api/v1/whatsapp/config")).json()["phone_number_id"] == "555"
    async with SessionLocal() as db:
        creds = await whatsapp_service.credentials(db, world.restaurants["B"])
    assert creds.token == KEY and creds.phone_number_id == "555"
    # owner may replace / remove it
    o = await login("A", "owner")
    r = await o.put("/api/v1/whatsapp/config", json={"api_key": KEY[:-4] + "ABCD"})
    assert r.json()["key_hint"] == "••••ABCD"
    assert (await o.delete("/api/v1/whatsapp/config")).status_code == 204
    assert (await m.get("/api/v1/whatsapp/config")).json()["configured"] is False


async def test_rejected_key_is_not_saved(world, login, monkeypatch):
    fake_meta(monkeypatch, valid=False)
    m = await login("A", "manager")
    r = await m.put("/api/v1/whatsapp/config", json={"api_key": KEY})
    assert r.status_code == 422 and r.json()["error"]["code"] == "KEY_REJECTED"
    fake_meta(monkeypatch, numbers=())
    r = await m.put("/api/v1/whatsapp/config", json={"api_key": KEY})
    assert r.status_code == 422 and r.json()["error"]["code"] == "NO_NUMBER"
    r = await m.put("/api/v1/whatsapp/config", json={"api_key": "short"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "KEY_FORMAT"
    assert (await m.get("/api/v1/whatsapp/config")).json()["configured"] is False


async def test_only_managers_and_owners_touch_the_key(world, login, monkeypatch):
    fake_meta(monkeypatch)
    for role in ("waiter", "kitchen", "cashier"):
        c = await login("A", role)
        assert (await c.get("/api/v1/whatsapp/config")).status_code == 403
        assert (await c.put("/api/v1/whatsapp/config", json={"api_key": KEY})).status_code == 403
        assert (await c.delete("/api/v1/whatsapp/config")).status_code == 403


async def test_without_a_key_messages_are_skipped(world, login, monkeypatch):
    _, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    r = await c.post("/api/v1/bills", json={"items": [{"dish_id": dishes["Masala Fries"], "quantity": 1}],
                                            "payment_mode": "cash", "customer_phone": "9811111111",
                                            "idempotency_key": uuid.uuid4().hex})
    [row] = (await c.get("/api/v1/bills/whatsapp-feed")).json()
    assert row["bill_id"] == r.json()["id"] and row["status"] == "skipped" and "API Configuration" in row["error"]


async def test_routing_rules_drive_directives(world, login, fake_whatsapp):  # noqa: F811
    m = await login("A", "manager")
    await m.patch(f"/api/v1/staff/{world.users[('A', 'kitchen')]}/duty", json={"on_duty": True})
    r = await m.post("/api/v1/whatsapp/rules", json={"name": "Kitchen on duty", "target_roles": ["kitchen"],
                                                      "on_duty_only": True})
    assert r.status_code == 201
    rule = r.json()
    assert (await m.post("/api/v1/whatsapp/rules", json={"name": "Kitchen on duty",
                                                         "target_roles": ["waiter"]})).status_code == 409
    assert (await m.post("/api/v1/whatsapp/rules", json={"name": "Nobody"})).status_code == 422
    bad = await m.post("/api/v1/whatsapp/rules", json={"name": "B staff",
                                                       "target_user_ids": [str(world.users[("B", "waiter")])]})
    assert bad.status_code == 404
    # the rule's conditions replace whatever else the request says
    d = await m.post("/api/v1/directives", json={"message": "Clean the fryer", "rule_id": rule["id"],
                                                 "target_roles": ["waiter", "cashier"]})
    assert d.status_code == 201, d.text
    assert [x["role"] for x in d.json()["recipients"]] == ["kitchen"] and d.json()["rule_id"] == rule["id"]
    assert [x["name"] for x in (await m.get("/api/v1/whatsapp/rules")).json()] == ["Kitchen on duty"]
    # tenant + role scoped
    bm = await login("B", "manager")
    assert (await bm.get("/api/v1/whatsapp/rules")).json() == []
    assert (await bm.post("/api/v1/directives", json={"message": "x x", "rule_id": rule["id"]})).status_code == 404
    assert (await bm.delete(f"/api/v1/whatsapp/rules/{rule['id']}")).status_code == 404
    for role in ("waiter", "kitchen", "cashier", "owner"):
        assert (await (await login("A", role)).get("/api/v1/whatsapp/rules")).status_code == 403
    assert (await m.delete(f"/api/v1/whatsapp/rules/{rule['id']}")).status_code == 204
    sent = (await m.get("/api/v1/directives")).json()
    assert sent[0]["rule_id"] is None  # history kept, link cleared


# ---------- 80 mm receipt ----------

async def test_receipt_geometry_and_typography(world, login):
    _, dishes = await setup_sample(login)
    c = await login("A", "cashier")
    items = [{"dish_id": dishes["Masala Fries"], "quantity": 2},
             {"dish_id": dishes["Hyderabadi Chicken Biryani"], "quantity": 1}]
    bill = (await c.post("/api/v1/bills", json={"items": items, "payment_mode": "upi",
                                                "idempotency_key": uuid.uuid4().hex})).json()
    r = await c.get(f"/api/v1/bills/{bill['id']}/receipt.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.headers["x-content-type-options"] == "nosniff"
    import io

    reader = PdfReader(io.BytesIO(r.content))
    assert len(reader.pages) == 1
    page = reader.pages[0]
    w_mm = float(page.mediabox.width) / 72 * 25.4
    h_pt = float(page.mediabox.height)
    assert abs(w_mm - 80) < 0.01

    runs = []
    page.extract_text(visitor_text=lambda t, cm, tm, font, size: t.strip() and runs.append(
        (t.strip(), font.get("/BaseFont") if font else None, size * tm[0], tm[4], tm[5])))
    fonts = {f for _, f, *_ in runs}
    assert fonts <= {"/Helvetica", "/Helvetica-Bold"}  # sans-serif only
    by_text = {t: (f, s, x, y) for t, f, s, x, y in runs}
    name = next(t for t in by_text if "Restaurant" in t or t == runs[0][0])
    f, s, x, _ = by_text[name]
    assert f == "/Helvetica-Bold" and round(s) == 16
    assert abs((x + _width(name, f, s) / 2) - 40 * 72 / 25.4) < 1  # centred
    f, s, _, y_total = by_text["TOTAL"]
    assert f == "/Helvetica-Bold" and round(s) == 14 and y_total < h_pt / 3  # lower third
    item = next(t for t in by_text if t.startswith("2 x Masala Fries"))
    f, s, x, _ = by_text[item]
    assert f == "/Helvetica" and round(s) == 10 and abs(x - 10 * 72 / 25.4) < 0.5  # 10 mm margin
    amount = f"Rs. {bill['lines'][0]['line_total']}"
    f, s, x, _ = by_text[amount]
    right_edge = x + _width(amount, f, s)
    assert abs(right_edge - 70 * 72 / 25.4) < 0.5  # right-aligned on the 10 mm margin
    assert x > 10 * 72 / 25.4 + 0.70 * 60 * 72 / 25.4 - 1  # inside the 30 % column
    assert b"/DeviceRGB" not in r.content or b" rg" not in r.content.replace(b"0 0 0 rg", b"")  # black only
    # other roles / restaurants cannot print it
    assert (await (await login("A", "waiter")).get(f"/api/v1/bills/{bill['id']}/receipt.pdf")).status_code == 403
    assert (await (await login("B", "cashier")).get(f"/api/v1/bills/{bill['id']}/receipt.pdf")).status_code == 404


def _width(text, font, size):
    from reportlab.pdfbase.pdfmetrics import stringWidth

    return stringWidth(text, font.lstrip("/"), size)


def test_receipt_long_names_wrap_inside_the_description_column():
    from datetime import UTC, datetime

    from app.services import pdf_service

    bill = {"bill_no": "2026-27/1", "created_at": datetime.now(UTC), "subtotal": "100.00", "discount": "0.00",
            "total": "100.00", "payment_mode": "cash",
            "lines": [{"quantity": 1, "name": "Very long dish name " * 6, "line_total": "100.00", "note": None}]}
    reader = PdfReader(__import__("io").BytesIO(pdf_service.bill_pdf("A Restaurant With A Long Name " * 2, bill)))
    runs = []
    reader.pages[0].extract_text(visitor_text=lambda t, cm, tm, font, size: t.strip() and runs.append(
        (t.strip(), font.get("/BaseFont"), size * tm[0], tm[4])))
    desc = [(t, f, s, x) for t, f, s, x in runs if t.startswith(("1 x", "Very", "long", "dish", "name"))]
    assert len(desc) > 1
    for t, f, s, x in desc:
        assert x + _width(t, f, s) <= (10 + 42) * 72 / 25.4 + 0.5  # stays in the 70 % column
