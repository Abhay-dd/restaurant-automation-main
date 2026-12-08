"""Dish photos (upload or external link), drag-and-drop order, kitchen out-of-stock (engineering blueprint §5)."""
import io
import uuid

from PIL import Image

MENU = "/api/v1/menu"


def png(w=40, h=30, mode="RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, (w, h), "red").save(buf, "PNG")
    return buf.getvalue()


async def _cat_and_dish(c, cat="Mains", dish="Biryani"):
    cid = (await c.post(f"{MENU}/categories", json={"name": cat})).json()["id"]
    d = (await c.post(f"{MENU}/dishes", json={"name": dish, "category_id": cid, "price": 200})).json()
    return cid, d


async def test_upload_photo_and_external_link(world, login, anon):
    m = await login("A", "manager")
    r = await m.post(f"{MENU}/images", content=png(3000, 2000), headers={"content-type": "image/png"})
    assert r.status_code == 201, r.text
    up = r.json()
    assert up["url"] == f"/api/v1/public/media/{up['id']}" and (up["width"], up["height"]) == (1200, 800)
    img = await anon.get(up["url"])
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    assert img.headers["x-content-type-options"] == "nosniff"
    assert Image.open(io.BytesIO(img.content)).size == (1200, 800)

    cid = (await m.post(f"{MENU}/categories", json={"name": "Mains"})).json()["id"]
    d = (await m.post(f"{MENU}/dishes", json={"name": "Biryani", "category_id": cid, "price": 200,
                                              "image_url": up["url"]})).json()
    assert d["image_url"] == up["url"]
    menu = (await anon.get(f"/api/v1/public/{world.slugs['A']}/menu")).json()
    assert menu["categories"][0]["dishes"][0]["image_url"] == up["url"]

    ext = "https://upload.wikimedia.org/wikipedia/commons/biryani.jpg"
    r = await m.patch(f"{MENU}/dishes/{d['id']}", json={"image_url": ext})
    assert r.json()["image_url"] == ext
    r = await m.patch(f"{MENU}/dishes/{d['id']}", json={"price": "210"})  # other edits keep the picture
    assert r.json()["image_url"] == ext
    assert (await m.patch(f"{MENU}/dishes/{d['id']}", json={"image_url": None})).json()["image_url"] is None
    for bad in ("javascript:alert(1)", "data:image/png;base64,xx", "ftp://x/y.png", 'https://x/"onerror=1'):
        assert (await m.patch(f"{MENU}/dishes/{d['id']}", json={"image_url": bad})).status_code == 422


async def test_upload_rejects_bad_files(world, login, anon):
    m = await login("A", "manager")
    r = await m.post(f"{MENU}/images", content=b"<svg onload=alert(1)>", headers={"content-type": "image/svg+xml"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "IMAGE_INVALID"
    gif = io.BytesIO()
    Image.new("RGB", (5, 5)).save(gif, "GIF")
    r = await m.post(f"{MENU}/images", content=gif.getvalue())
    assert r.status_code == 422 and r.json()["error"]["code"] == "IMAGE_TYPE"
    assert (await m.post(f"{MENU}/images", content=b"")).status_code == 422
    r = await m.post(f"{MENU}/images", content=b"0" * (5 * 1024 * 1024 + 10))
    assert r.status_code == 413
    transparent = await m.post(f"{MENU}/images", content=png(10, 10, "RGBA"))
    assert (await anon.get(transparent.json()["url"])).headers["content-type"] == "image/png"
    assert (await anon.get(f"/api/v1/public/media/{uuid.uuid4()}")).status_code == 404
    assert (await (await login("A", "waiter")).post(f"{MENU}/images", content=png())).status_code == 403


async def test_photo_of_another_restaurant_cannot_be_used(world, login):
    b = await login("B", "manager")
    b_url = (await b.post(f"{MENU}/images", content=png())).json()["url"]
    a = await login("A", "manager")
    _, d = await _cat_and_dish(a)
    r = await a.patch(f"{MENU}/dishes/{d['id']}", json={"image_url": b_url})
    assert r.status_code == 404


async def test_drag_and_drop_order_persists_everywhere(world, login, anon):
    m = await login("A", "manager")
    c1, d1 = await _cat_and_dish(m, "Starters", "Soup")
    c2, d2 = await _cat_and_dish(m, "Mains", "Biryani")
    d3 = (await m.post(f"{MENU}/dishes", json={"name": "Curry", "category_id": c2, "price": 150})).json()

    r = await m.put(f"{MENU}/categories/order", json={"ids": [c2, c1]})
    assert r.status_code == 200 and [c["id"] for c in r.json()] == [c2, c1]
    r = await m.put(f"{MENU}/dishes/order", json={"category_id": c2, "ids": [d3["id"], d2["id"]]})
    assert r.status_code == 200
    # a dish dragged from Starters into Mains moves there
    await m.put(f"{MENU}/dishes/order", json={"category_id": c2, "ids": [d3["id"], d1["id"], d2["id"]]})

    menu = (await anon.get(f"/api/v1/public/{world.slugs['A']}/menu")).json()
    assert [c["name"] for c in menu["categories"]] == ["Mains"]  # Starters is now empty, so hidden for guests
    assert [d["name"] for d in menu["categories"][0]["dishes"]] == ["Curry", "Soup", "Biryani"]
    staff = (await (await login("A", "waiter")).get(f"{MENU}/dishes")).json()
    assert [d["name"] for d in staff if d["category_id"] == c2] == ["Curry", "Soup", "Biryani"]

    assert (await m.put(f"{MENU}/categories/order", json={"ids": [c1, c1]})).status_code == 422
    b = await login("B", "manager")
    b_cat, b_dish = await _cat_and_dish(b)
    assert (await m.put(f"{MENU}/categories/order", json={"ids": [c1, b_cat]})).status_code == 404
    assert (await m.put(f"{MENU}/dishes/order", json={"category_id": c1, "ids": [b_dish["id"]]})).status_code == 404
    assert (await m.put(f"{MENU}/dishes/order", json={"category_id": b_cat, "ids": [d1["id"]]})).status_code == 404
    waiter = await login("A", "waiter")
    assert (await waiter.put(f"{MENU}/categories/order", json={"ids": [c1]})).status_code == 403
    # B is untouched
    assert (await b.get(f"{MENU}/dishes")).json()[0]["category_id"] == b_cat


async def test_kitchen_out_of_stock_blocks_waiter_and_guest_orders(world, login, anon):
    m = await login("A", "manager")
    _, d = await _cat_and_dish(m)
    t = (await m.post("/api/v1/tables", json={"number": 1})).json()
    kitchen = await login("A", "kitchen")
    assert (await kitchen.patch(f"{MENU}/dishes/{d['id']}/availability", json={"available": False})).status_code == 200
    item = {"items": [{"dish_id": d["id"], "quantity": 1}]}
    r = await (await login("A", "waiter")).post("/api/v1/orders", json={
        **item, "table_id": t["id"], "idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 422 and r.json()["error"]["code"] == "DISH_SOLD_OUT"
    token = t["url"].rsplit("/", 1)[1]
    r = await anon.post(f"/api/v1/public/{world.slugs['A']}/t/{token}/orders",
                        json={**item, "idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 422 and r.json()["error"]["code"] == "DISH_SOLD_OUT"
    menu = (await anon.get(f"/api/v1/public/{world.slugs['A']}/menu")).json()
    assert menu["categories"][0]["dishes"][0]["sold_out"] is True
    await kitchen.patch(f"{MENU}/dishes/{d['id']}/availability", json={"available": True})
    r = await anon.post(f"/api/v1/public/{world.slugs['A']}/t/{token}/orders",
                        json={**item, "idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 201


async def test_kitchen_marks_one_portion_out_of_stock(world, login, anon):
    m = await login("A", "manager")
    cid = (await m.post(f"{MENU}/categories", json={"name": "Mains"})).json()["id"]
    d = (await m.post(f"{MENU}/dishes", json={"name": "Biryani", "category_id": cid, "price": 240,
                                              "price_half": 130})).json()
    assert d["orderable_portions"] == ["half", "full"]
    t = (await m.post("/api/v1/tables", json={"number": 1})).json()
    token = t["url"].rsplit("/", 1)[1]
    kitchen = await login("A", "kitchen")
    r = await kitchen.patch(f"{MENU}/dishes/{d['id']}/availability", json={"available": False, "portion": "half"})
    assert r.status_code == 200 and r.json()["sold_out_portions"] == ["half"]
    assert r.json()["orderable_portions"] == ["full"] and r.json()["available"] is True
    r = await kitchen.patch(f"{MENU}/dishes/{d['id']}/availability", json={"available": False, "portion": "quarter"})
    assert r.status_code == 422  # not sold as a quarter

    guest = (await anon.get(f"/api/v1/public/{world.slugs['A']}/menu")).json()["categories"][0]["dishes"][0]
    assert guest["sold_out_portions"] == ["half"] and guest["sold_out"] is False

    def order(portion):
        return {"items": [{"dish_id": d["id"], "portion": portion, "quantity": 1}], "idempotency_key": uuid.uuid4().hex}

    url = f"/api/v1/public/{world.slugs['A']}/t/{token}/orders"
    r = await anon.post(url, json=order("half"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "DISH_SOLD_OUT"
    assert "Half" in r.json()["error"]["message"]
    waiter = await login("A", "waiter")
    r = await waiter.post("/api/v1/orders", json={**order("half"), "table_id": t["id"]})
    assert r.status_code == 422
    assert (await anon.post(url, json=order("full"))).status_code == 201

    # every size out -> the whole dish shows as sold out
    await kitchen.patch(f"{MENU}/dishes/{d['id']}/availability", json={"available": False, "portion": "full"})
    guest = (await anon.get(f"/api/v1/public/{world.slugs['A']}/menu")).json()["categories"][0]["dishes"][0]
    assert guest["sold_out"] is True
    r = await kitchen.patch(f"{MENU}/dishes/{d['id']}/availability", json={"available": True, "portion": "half"})
    assert r.json()["sold_out_portions"] == ["full"] and r.json()["orderable_portions"] == ["half"]
