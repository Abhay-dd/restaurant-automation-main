"""Menu (blueprint §5.2, §7.5 item 5, §9.1). Prices go in as rupees and are stored as integer paise."""
import pytest

MENU = "/api/v1/menu"


async def _category(c, name="Starters"):
    r = await c.post(f"{MENU}/categories", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_create_and_list_dish_with_paise(world, login):
    c = await login("A", "manager")
    cat = await _category(c)
    r = await c.post(f"{MENU}/dishes", json={"name": "Paneer Tikka", "category_id": cat, "price": "189.50",
                                             "veg": True})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["price"] == "189.50" and d["price_paise"] == 18950 and d["veg"] is True and d["available"] is True
    listed = (await (await login("A", "waiter")).get(f"{MENU}/dishes")).json()
    assert [x["name"] for x in listed] == ["Paneer Tikka"]


@pytest.mark.parametrize("price", ["0", "-5", "10.555", "abc", 1_000_001, 12.345])
async def test_invalid_prices_rejected(world, login, price):
    c = await login("A", "manager")
    cat = await _category(c)
    r = await c.post(f"{MENU}/dishes", json={"name": "Bad", "category_id": cat, "price": price})
    assert r.status_code == 422, r.text


async def test_update_price_name_and_archive(world, login):
    c = await login("A", "manager")
    cat = await _category(c)
    dish = (await c.post(f"{MENU}/dishes", json={"name": "Dal", "category_id": cat, "price": 120})).json()
    r = await c.patch(f"{MENU}/dishes/{dish['id']}", json={"price": 135, "name": "Dal Makhani"})
    assert r.json()["price_paise"] == 13500 and r.json()["name"] == "Dal Makhani"
    await c.patch(f"{MENU}/dishes/{dish['id']}", json={"archived": True})
    assert (await c.get(f"{MENU}/dishes")).json() == []
    assert len((await c.get(f"{MENU}/dishes", params={"include_archived": "true"})).json()) == 1


async def test_kitchen_marks_sold_out(world, login):
    m = await login("A", "manager")
    cat = await _category(m)
    dish = (await m.post(f"{MENU}/dishes", json={"name": "Biryani", "category_id": cat, "price": 240})).json()
    k = await login("A", "kitchen")
    r = await k.patch(f"{MENU}/dishes/{dish['id']}/availability", json={"available": False})
    assert r.status_code == 200 and r.json()["available"] is False
    assert (await k.patch(f"{MENU}/dishes/{dish['id']}", json={"price": 1})).status_code == 403


async def test_duplicate_names_conflict(world, login):
    c = await login("A", "manager")
    cat = await _category(c)
    r = await c.post(f"{MENU}/categories", json={"name": "Starters"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CATEGORY_EXISTS"
    await c.post(f"{MENU}/dishes", json={"name": "Dal", "category_id": cat, "price": 100})
    r = await c.post(f"{MENU}/dishes", json={"name": "Dal", "category_id": cat, "price": 100})
    assert r.status_code == 409 and r.json()["error"]["code"] == "DISH_EXISTS"
    # Same names are fine in another restaurant
    b = await login("B", "manager")
    assert (await b.post(f"{MENU}/categories", json={"name": "Starters"})).status_code == 201


async def test_guests_cannot_set_prices_via_unknown_fields(world, login):
    c = await login("A", "manager")
    cat = await _category(c)
    body = {"name": "X", "category_id": cat, "price": 10, "price_paise": 1,
            "restaurant_id": str(world.restaurants["B"])}
    assert (await c.post(f"{MENU}/dishes", json=body)).status_code == 422


async def test_sample_menu_loads_blueprint_dishes_once(world, login):
    c = await login("A", "manager")
    r = await c.post(f"{MENU}/sample")
    assert r.json() == {"categories_created": 5, "dishes_created": 5, "dishes_skipped": 0}
    dishes = {d["name"]: d for d in (await c.get(f"{MENU}/dishes")).json()}
    assert dishes["Classic Chicken Burger"]["price"] == "180.00"
    assert dishes["Hyderabadi Chicken Biryani"]["price_paise"] == 24000
    assert dishes["Grilled Chicken Shawarma Plate"]["price_paise"] == 21000
    assert dishes["Masala Fries"]["price_paise"] == 11000 and dishes["Masala Fries"]["veg"] is True
    assert dishes["Fresh Lime Soda"]["price_paise"] == 7000
    assert [x["name"] for x in (await c.get(f"{MENU}/categories")).json()] == [
        "Burgers", "Mains", "Platters", "Sides", "Beverages"
    ]
    again = (await c.post(f"{MENU}/sample")).json()
    assert again == {"categories_created": 0, "dishes_created": 0, "dishes_skipped": 5}
    # Only restaurant A got it
    assert (await (await login("B", "manager")).get(f"{MENU}/dishes")).json() == []
