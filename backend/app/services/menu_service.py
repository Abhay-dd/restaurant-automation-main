"""Menu: categories and dishes. Every query is scoped to principal.restaurant_id (tenancy lives here)."""
import io
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import undefer

from app.deps import Principal
from app.errors import AppError, not_found
from app.models import Category, Dish, Media
from app.schemas.menu import CategoryCreate, CategoryOrder, CategoryUpdate, DishCreate, DishOrder, DishUpdate
from app.services.common import conflict_from
from app.services.sample_menu import SAMPLE_CATEGORIES, SAMPLE_DISHES
from app.utils.money import paise_to_rupees, rupees_to_paise

MEDIA_PREFIX = "/api/v1/public/media/"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000  # refuse "decompression bombs" before decoding
MAX_SIDE = 1200  # stored photos are scaled down to this
PORTION_ORDER = ("quarter", "half", "full")
MAX_DISHES = 500


def offered_portions(d: Dish) -> list[str]:
    prices = {"quarter": d.price_quarter_paise, "half": d.price_half_paise, "full": d.price_paise}
    return [x for x in PORTION_ORDER if prices[x]]


def orderable_portions(d: Dish) -> list[str]:
    """Sizes a guest or waiter can order now."""
    if not d.available or d.archived:
        return []
    out = set(d.sold_out_portions or [])
    return [x for x in offered_portions(d) if x not in out]
MAX_CATEGORIES = 100


def dish_out(d: Dish) -> dict:
    return {
        "id": d.id,
        "category_id": d.category_id,
        "name": d.name,
        "description": d.description,
        "price": paise_to_rupees(d.price_paise),
        "price_paise": d.price_paise,
        "price_half": paise_to_rupees(d.price_half_paise) if d.price_half_paise else None,
        "price_quarter": paise_to_rupees(d.price_quarter_paise) if d.price_quarter_paise else None,
        "veg": d.veg,
        "available": d.available,
        "sold_out_portions": [x for x in PORTION_ORDER if x in (d.sold_out_portions or [])],
        "orderable_portions": orderable_portions(d),
        "archived": d.archived,
        "sort_order": d.sort_order,
        "image_url": d.image_url,
    }


async def _commit(p: Principal) -> None:
    try:
        await p.session.commit()
    except IntegrityError as exc:
        await p.session.rollback()
        raise conflict_from(exc) from None


async def _category(p: Principal, category_id: UUID) -> Category:
    cat = await p.session.scalar(
        select(Category).where(Category.id == category_id, Category.restaurant_id == p.restaurant_id)
    )
    if not cat:
        raise not_found("Category")
    return cat


async def _dish(p: Principal, dish_id: UUID) -> Dish:
    dish = await p.session.scalar(select(Dish).where(Dish.id == dish_id, Dish.restaurant_id == p.restaurant_id))
    if not dish:
        raise not_found("Dish")
    return dish


async def _count(p: Principal, model) -> int:
    return await p.session.scalar(
        select(func.count()).select_from(model).where(model.restaurant_id == p.restaurant_id)
    )


# ---------- categories ----------

async def list_categories(p: Principal, include_archived: bool = False) -> list[Category]:
    stmt = select(Category).where(Category.restaurant_id == p.restaurant_id)
    if not include_archived:
        stmt = stmt.where(Category.archived.is_(False))
    return list((await p.session.scalars(stmt.order_by(Category.sort_order, Category.name))).all())


async def create_category(p: Principal, data: CategoryCreate) -> Category:
    if await _count(p, Category) >= MAX_CATEGORIES:
        raise AppError(422, "LIMIT_REACHED", f"A restaurant can have at most {MAX_CATEGORIES} categories")
    cat = Category(restaurant_id=p.restaurant_id, name=data.name, sort_order=data.sort_order)
    p.session.add(cat)
    await _commit(p)
    return cat


async def update_category(p: Principal, category_id: UUID, data: CategoryUpdate) -> Category:
    cat = await _category(p, category_id)
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(cat, key, value)
    await _commit(p)
    return cat


# ---------- dishes ----------

async def list_dishes(p: Principal, include_archived: bool = False) -> list[dict]:
    stmt = select(Dish).where(Dish.restaurant_id == p.restaurant_id)
    if not include_archived:
        stmt = stmt.where(Dish.archived.is_(False))
    rows = (await p.session.scalars(stmt.order_by(Dish.sort_order, Dish.name))).all()
    return [dish_out(d) for d in rows]


async def create_dish(p: Principal, data: DishCreate) -> dict:
    await _category(p, data.category_id)  # must belong to this restaurant
    if await _count(p, Dish) >= MAX_DISHES:
        raise AppError(422, "LIMIT_REACHED", f"A restaurant can have at most {MAX_DISHES} dishes")
    dish = Dish(
        restaurant_id=p.restaurant_id,
        category_id=data.category_id,
        name=data.name,
        description=data.description,
        price_paise=rupees_to_paise(data.price),
        price_half_paise=rupees_to_paise(data.price_half) if data.price_half is not None else None,
        price_quarter_paise=rupees_to_paise(data.price_quarter) if data.price_quarter is not None else None,
        veg=data.veg,
        available=data.available,
        sort_order=data.sort_order,
        image_url=await _checked_image(p, data.image_url),
    )
    p.session.add(dish)
    await _commit(p)
    return dish_out(dish)


async def update_dish(p: Principal, dish_id: UUID, data: DishUpdate) -> dict:
    dish = await _dish(p, dish_id)
    raw = data.model_dump(exclude_unset=True)
    for field, column in (("price_half", "price_half_paise"), ("price_quarter", "price_quarter_paise")):
        if field in raw:  # explicit null clears the portion
            value = raw.pop(field)
            setattr(dish, column, rupees_to_paise(value) if value is not None else None)
    if "image_url" in raw:  # explicit null removes the picture
        dish.image_url = await _checked_image(p, raw.pop("image_url"))
    changes = {k: v for k, v in raw.items() if v is not None}
    if "category_id" in changes:
        await _category(p, changes["category_id"])
    if "price" in changes:
        dish.price_paise = rupees_to_paise(changes.pop("price"))
    for key, value in changes.items():
        setattr(dish, key, value)
    await _commit(p)
    return dish_out(dish)


async def set_availability(p: Principal, dish_id: UUID, available: bool, portion: str | None = None) -> dict:
    """Out-of-stock toggle (Manager and Kitchen): the whole dish, or one portion size. Guest and waiter
    ordering refuses it at once (order_service.build_items)."""
    dish = await _dish(p, dish_id)
    if portion is None:
        dish.available = available
    else:
        if portion not in offered_portions(dish):
            raise AppError(422, "PORTION_UNAVAILABLE", f"{dish.name} is not sold as a {portion} portion")
        out = set(dish.sold_out_portions or [])
        out.discard(portion) if available else out.add(portion)
        dish.sold_out_portions = [x for x in PORTION_ORDER if x in out]  # new list: SQLAlchemy sees the change
    await _commit(p)
    return dish_out(dish)


async def load_sample_menu(p: Principal) -> dict:
    """Blueprint §9.1, loadable in one click. Idempotent: existing names are left untouched."""
    cats = {c.name: c for c in await list_categories(p, include_archived=True)}
    existing = set(
        (await p.session.scalars(select(Dish.name).where(Dish.restaurant_id == p.restaurant_id))).all()
    )
    created_cats = created = skipped = 0
    for i, name in enumerate(SAMPLE_CATEGORIES):
        if name not in cats:
            cats[name] = Category(restaurant_id=p.restaurant_id, name=name, sort_order=i)
            p.session.add(cats[name])
            created_cats += 1
    await p.session.flush()
    for i, (name, cat, price_paise, veg, desc) in enumerate(SAMPLE_DISHES):
        if name in existing:
            skipped += 1
            continue
        p.session.add(
            Dish(
                restaurant_id=p.restaurant_id, category_id=cats[cat].id, name=name, description=desc,
                price_paise=price_paise, veg=veg, sort_order=i,
            )
        )
        created += 1
    await _commit(p)
    return {"categories_created": created_cats, "dishes_created": created, "dishes_skipped": skipped}


# ---------- dish photos ----------

async def _checked_image(p: Principal, url: str | None) -> str | None:
    """An uploaded photo must belong to this restaurant; external links are kept as given."""
    if url and url.startswith(MEDIA_PREFIX):
        media_id = UUID(url.removeprefix(MEDIA_PREFIX))
        owner = await p.session.scalar(select(Media.restaurant_id).where(Media.id == media_id))
        if owner != p.restaurant_id:
            raise not_found("Image")
    return url or None


def _reencode(body: bytes) -> tuple[bytes, str, int, int]:
    """Decode with Pillow (only JPEG/PNG/WebP), scale down, re-encode. Re-encoding drops anything that is not
    pixels (metadata, scripts hidden in the file)."""
    from PIL import Image, ImageOps, UnidentifiedImageError  # lazy: Pillow is only needed here and for QR codes

    try:
        with Image.open(io.BytesIO(body)) as probe:
            fmt, (w, h) = probe.format, probe.size
            if fmt not in ("JPEG", "PNG", "WEBP"):
                raise AppError(422, "IMAGE_TYPE", "Upload a JPG, PNG or WebP photo")
            if w * h > MAX_PIXELS:
                raise AppError(422, "IMAGE_TOO_LARGE", "This photo has too many pixels")
            img = ImageOps.exif_transpose(probe)
            img.thumbnail((MAX_SIDE, MAX_SIDE))
            out = io.BytesIO()
            if img.mode in ("RGBA", "LA", "P"):
                img.convert("RGBA").save(out, "PNG", optimize=True)
                ctype = "image/png"
            else:
                img.convert("RGB").save(out, "JPEG", quality=85, optimize=True)
                ctype = "image/jpeg"
            return out.getvalue(), ctype, img.width, img.height
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise AppError(422, "IMAGE_INVALID", "This file is not a readable image") from None


async def upload_image(p: Principal, body: bytes) -> dict:
    if not body:
        raise AppError(422, "IMAGE_INVALID", "The file is empty")
    if len(body) > MAX_UPLOAD_BYTES:
        raise AppError(413, "IMAGE_TOO_LARGE", "Photos can be at most 5 MB")
    data, ctype, w, h = _reencode(body)
    m = Media(restaurant_id=p.restaurant_id, content_type=ctype, size_bytes=len(data), width=w, height=h,
              data=data, created_by=p.user.id)
    p.session.add(m)
    await p.session.commit()
    return {"id": m.id, "url": f"{MEDIA_PREFIX}{m.id}", "width": w, "height": h, "size_bytes": len(data)}


# ---------- drag-and-drop order ----------

async def reorder_categories(p: Principal, data: CategoryOrder) -> list[Category]:
    if len(set(data.ids)) != len(data.ids):
        raise AppError(422, "DUPLICATE_IDS", "Each category may appear once")
    cats = {c.id: c for c in await p.session.scalars(
        select(Category).where(Category.restaurant_id == p.restaurant_id, Category.id.in_(data.ids)))}
    if len(cats) != len(data.ids):
        raise not_found("Category")
    for i, cid in enumerate(data.ids):
        cats[cid].sort_order = i
    await _commit(p)
    return await list_categories(p)


async def reorder_dishes(p: Principal, data: DishOrder) -> list[dict]:
    await _category(p, data.category_id)
    if len(set(data.ids)) != len(data.ids):
        raise AppError(422, "DUPLICATE_IDS", "Each dish may appear once")
    dishes = {d.id: d for d in await p.session.scalars(
        select(Dish).where(Dish.restaurant_id == p.restaurant_id, Dish.id.in_(data.ids)))}
    if len(dishes) != len(data.ids):
        raise not_found("Dish")
    for i, did in enumerate(data.ids):
        dishes[did].category_id, dishes[did].sort_order = data.category_id, i
    await _commit(p)
    return await list_dishes(p)


async def media_bytes(db, media_id: UUID) -> tuple[bytes, str]:
    m = await db.scalar(select(Media).where(Media.id == media_id).options(undefer(Media.data)))
    if not m:
        raise AppError(404, "NOT_FOUND", "Image not found")
    return m.data, m.content_type
