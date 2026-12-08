"""Guest routes (no login). The restaurant is resolved from the slug and table token, and every query
is scoped to that restaurant explicitly.

Rules (hard rule 11, blueprint §4.2 and §8):
- An unknown slug, an unknown token, a token from another restaurant and an inactive table all return
  the SAME 404, so guests cannot probe what exists.
- A force-stopped restaurant (or chain) returns 403 SERVICE_PAUSED: the guest page shows "service paused".
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import AppError
from app.models import Category, DiningTable, Dish, Restaurant
from app.services import menu_service
from app.utils.money import paise_to_rupees


def portions_of(d: Dish) -> dict[str, str]:
    """Portion sizes on sale with their prices, e.g. {"full": "240.00", "half": "130.00"}."""
    out = {"full": paise_to_rupees(d.price_paise)}
    if d.price_half_paise:
        out["half"] = paise_to_rupees(d.price_half_paise)
    if d.price_quarter_paise:
        out["quarter"] = paise_to_rupees(d.price_quarter_paise)
    return out


def _not_found() -> AppError:
    return AppError(404, "NOT_FOUND", "This table link is not valid")


def _paused() -> AppError:
    return AppError(403, "SERVICE_PAUSED", "Ordering is paused at this restaurant right now")


async def _restaurant(db: AsyncSession, slug: str) -> Restaurant:
    restaurant = await db.scalar(select(Restaurant).where(Restaurant.slug == slug.lower()))
    if not restaurant:
        raise _not_found()
    return restaurant


def _assert_open(restaurant: Restaurant) -> None:
    if not restaurant.active or not restaurant.group.active:
        raise _paused()


async def resolve_table(db: AsyncSession, slug: str, token: str) -> tuple[Restaurant, DiningTable]:
    restaurant = await _restaurant(db, slug)
    table = await db.scalar(
        select(DiningTable).where(
            DiningTable.restaurant_id == restaurant.id,
            DiningTable.public_token == token,
            DiningTable.active.is_(True),
        )
    )
    if not table:
        raise _not_found()
    _assert_open(restaurant)
    return restaurant, table


async def table_info(db: AsyncSession, slug: str, token: str) -> dict:
    restaurant, table = await resolve_table(db, slug, token)
    return {
        "restaurant_name": restaurant.name,
        "restaurant_slug": restaurant.slug,
        "table_label": table.label,
        "table_number": table.number,
    }


async def menu(db: AsyncSession, slug: str) -> dict:
    """Live menu: active categories with non-archived dishes; sold-out dishes stay visible with a badge."""
    restaurant = await _restaurant(db, slug)
    _assert_open(restaurant)
    cats = (
        await db.scalars(
            select(Category)
            .where(Category.restaurant_id == restaurant.id, Category.archived.is_(False))
            .order_by(Category.sort_order, Category.name)
        )
    ).all()
    dishes = (
        await db.scalars(
            select(Dish)
            .where(Dish.restaurant_id == restaurant.id, Dish.archived.is_(False))
            .order_by(Dish.sort_order, Dish.name)
        )
    ).all()
    by_cat: dict = {c.id: [] for c in cats}
    for d in dishes:
        if d.category_id in by_cat:
            by_cat[d.category_id].append(
                {
                    "id": d.id,
                    "name": d.name,
                    "description": d.description,
                    "price": paise_to_rupees(d.price_paise),
                    "portions": portions_of(d),
                    "image_url": d.image_url,
                    "veg": d.veg,
                    "sold_out_portions": [x for x in d.sold_out_portions or [] if x in portions_of(d)],
                    "sold_out": not menu_service.orderable_portions(d),  # nothing orderable: grey out
                }
            )
    return {
        "restaurant_name": restaurant.name,
        "currency": restaurant.currency,
        "categories": [{"id": c.id, "name": c.name, "dishes": by_cat[c.id]} for c in cats if by_cat[c.id]],
    }
