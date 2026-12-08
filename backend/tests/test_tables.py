"""Tables, QR codes (blueprint §8) and the guest menu routes (§7.1, §4.2)."""
TABLES = "/api/v1/tables"


def _token(table: dict) -> str:
    return table["url"].rsplit("/", 1)[1]


async def test_create_single_and_bulk(world, login):
    c = await login("A", "manager")
    r = await c.post(TABLES, json={"number": 1})
    assert r.status_code == 201 and r.json()["label"] == "T1"
    assert r.json()["url"].startswith("http://test/r/rest-a/t/")  # the address the browser used
    bulk = (await c.post(f"{TABLES}/bulk", json={"count": 3})).json()
    assert [t["label"] for t in bulk] == ["T2", "T3", "T4"]
    tokens = {_token(t) for t in (await c.get(TABLES)).json()}
    assert len(tokens) == 4 and all(len(t) >= 16 for t in tokens)  # unguessable, never the table number
    r = await c.post(TABLES, json={"number": 2})
    assert r.status_code == 409 and r.json()["error"]["code"] == "TABLE_NUMBER_TAKEN"


async def test_qr_png_and_svg_downloads(world, login):
    c = await login("A", "manager")
    t = (await c.post(TABLES, json={"number": 7})).json()
    png = await c.get(f"{TABLES}/{t['id']}/qr")
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    assert png.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert 'filename="rest-a-T7.png"' in png.headers["content-disposition"]
    svg = await c.get(f"{TABLES}/{t['id']}/qr", params={"format": "svg"})
    assert svg.status_code == 200 and svg.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in svg.content and b">T7</text>" in svg.content
    assert (await c.get(f"{TABLES}/{t['id']}/qr", params={"format": "gif"})).status_code == 422


async def test_regenerate_token_invalidates_old_qr(world, login, anon):
    c = await login("A", "manager")
    t = (await c.post(TABLES, json={"number": 1})).json()
    old = _token(t)
    assert (await anon.get(f"/api/v1/public/rest-a/t/{old}")).status_code == 200
    new = (await c.post(f"{TABLES}/{t['id']}/regenerate-token")).json()
    assert _token(new) != old
    assert (await anon.get(f"/api/v1/public/rest-a/t/{old}")).status_code == 404
    assert (await anon.get(f"/api/v1/public/rest-a/t/{_token(new)}")).json()["table_label"] == "T1"


async def test_guest_table_and_menu(world, login, anon):
    m = await login("A", "manager")
    await m.post("/api/v1/menu/sample")
    fries = next(d for d in (await m.get("/api/v1/menu/dishes")).json() if d["name"] == "Masala Fries")
    await m.patch(f"/api/v1/menu/dishes/{fries['id']}/availability", json={"available": False})
    t = (await m.post(TABLES, json={"number": 3})).json()

    info = (await anon.get(f"/api/v1/public/rest-a/t/{_token(t)}")).json()
    assert info == {"restaurant_name": "Restaurant A", "restaurant_slug": "rest-a",
                    "table_label": "T3", "table_number": 3}
    menu = (await anon.get("/api/v1/public/rest-a/menu")).json()
    assert menu["currency"] == "INR" and len(menu["categories"]) == 5
    dishes = {d["name"]: d for c in menu["categories"] for d in c["dishes"]}
    assert dishes["Masala Fries"]["sold_out"] is True and dishes["Fresh Lime Soda"]["price"] == "70.00"
    assert "price_paise" not in str(menu) and "archived" not in str(menu)


async def test_guest_404s_are_identical(world, login, anon):
    m = await login("A", "manager")
    t = (await m.post(TABLES, json={"number": 1})).json()
    await m.patch(f"{TABLES}/{t['id']}", json={"active": False})
    bodies = []
    for path in [
        f"/api/v1/public/rest-a/t/{_token(t)}",            # inactive table
        "/api/v1/public/rest-a/t/AAAAAAAAAAAAAAAA",         # unknown token
        f"/api/v1/public/no-such-place/t/{_token(t)}",      # unknown slug
    ]:
        r = await anon.get(path)
        assert r.status_code == 404
        bodies.append(r.json())
    assert bodies[0] == bodies[1] == bodies[2]
    assert (await anon.get("/api/v1/public/no-such-place/menu")).json() == bodies[0]


async def test_force_stop_pauses_guest_pages(world, login, anon):
    m = await login("A", "manager")
    t = (await m.post(TABLES, json={"number": 1})).json()
    admin = await login(None, "super_admin")
    await admin.patch(f"/api/v1/admin/restaurants/{world.restaurants['A']}", json={"active": False})
    for path in (f"/api/v1/public/rest-a/t/{_token(t)}", "/api/v1/public/rest-a/menu"):
        r = await anon.get(path)
        assert r.status_code == 403 and r.json()["error"]["code"] == "SERVICE_PAUSED"
    await admin.patch(f"/api/v1/admin/restaurants/{world.restaurants['A']}", json={"active": True})
    assert (await anon.get(f"/api/v1/public/rest-a/t/{_token(t)}")).status_code == 200
    # Chain stop pauses too
    await admin.patch(f"/api/v1/admin/groups/{world.group_id}", json={"active": False})
    assert (await anon.get("/api/v1/public/rest-b/menu")).json()["error"]["code"] == "SERVICE_PAUSED"


async def test_qr_url_follows_browser_address_unless_configured(world, login, monkeypatch):
    """Phones cannot open localhost: with PUBLIC_APP_URL empty the QR uses the address the manager opened
    the app with (e.g. the Mac's Wi-Fi address through the Vite proxy); a configured domain always wins."""
    from app.config import settings

    c = await login("A", "manager")
    t = (await c.post(TABLES, json={"number": 1})).json()
    lan = (await c.get(TABLES, headers={"host": "192.168.1.5:5173"})).json()[0]["url"]
    assert lan == f"http://192.168.1.5:5173/r/rest-a/t/{_token(t)}"
    https = (await c.get(TABLES, headers={"host": "menu.example.in", "x-forwarded-proto": "https"})).json()
    assert https[0]["url"].startswith("https://menu.example.in/r/rest-a/t/")
    fwd = (await c.get(TABLES, headers={"host": "127.0.0.1:8000", "x-forwarded-host": "192.168.1.9:5173"})).json()
    assert fwd[0]["url"].startswith("http://192.168.1.9:5173/r/")  # behind the Vite proxy / nginx
    bad = (await c.get(TABLES, headers={"host": "evil.com/<script>"})).json()
    assert bad[0]["url"].startswith("http://localhost:5173/r/")  # malformed Host is never used
    svg = (await c.get(f"{TABLES}/{t['id']}/qr", params={"format": "svg"}, headers={"host": "192.168.1.5:5173"}))
    assert svg.status_code == 200 and svg.headers["content-type"].startswith("image/svg")
    monkeypatch.setattr(settings, "PUBLIC_APP_URL", "https://order.example.in/")
    fixed = (await c.get(TABLES, headers={"host": "192.168.1.5:5173"})).json()
    assert fixed[0]["url"] == f"https://order.example.in/r/rest-a/t/{_token(t)}"


async def test_dish_portion_prices_persist_and_clear(world, login):
    """Editing Half/Quarter prices is saved and comes back on reload; clearing one keeps the others."""
    c = await login("A", "manager")
    cat = (await c.post("/api/v1/menu/categories", json={"name": "Mains"})).json()["id"]
    d = (await c.post("/api/v1/menu/dishes", json={"name": "Biryani", "category_id": cat, "price": "240",
                                                   "price_half": "130"})).json()
    assert (d["price"], d["price_half"], d["price_quarter"]) == ("240.00", "130.00", None)
    # the edit form sends every field back, including unchanged ones
    r = await c.patch(f"/api/v1/menu/dishes/{d['id']}", json={
        "name": "Biryani", "category_id": cat, "price": "250.00", "price_half": "135.50", "price_quarter": "70",
        "veg": False, "description": None})
    assert r.status_code == 200, r.text
    reloaded = next(x for x in (await c.get("/api/v1/menu/dishes")).json() if x["id"] == d["id"])
    assert (reloaded["price"], reloaded["price_half"], reloaded["price_quarter"]) == ("250.00", "135.50", "70.00")
    # renaming alone never resets prices
    await c.patch(f"/api/v1/menu/dishes/{d['id']}", json={"name": "Hyderabadi Biryani"})
    reloaded = next(x for x in (await c.get("/api/v1/menu/dishes")).json() if x["id"] == d["id"])
    assert (reloaded["price"], reloaded["price_half"], reloaded["price_quarter"]) == ("250.00", "135.50", "70.00")
    await c.patch(f"/api/v1/menu/dishes/{d['id']}", json={"price_half": None})
    reloaded = next(x for x in (await c.get("/api/v1/menu/dishes")).json() if x["id"] == d["id"])
    assert (reloaded["price_half"], reloaded["price_quarter"]) == (None, "70.00")
    bad = await c.patch(f"/api/v1/menu/dishes/{d['id']}", json={"price_half": "0"})
    assert bad.status_code == 422
