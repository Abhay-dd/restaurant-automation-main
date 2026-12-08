"""Inventory + food: ingredients, recipes and the append-only stock ledger (blueprint §5.4, §9).

Every query is scoped to principal.restaurant_id. Stock changes ONLY through `_move`, which writes a
ledger row and updates the cached total in the same transaction (hard rule 6).
"""
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import Principal
from app.errors import AppError, not_found
from app.models import PORTIONS, Dish, Ingredient, RecipeLine, StockMovement
from app.schemas.inventory import IngredientCreate, IngredientUpdate, RecipeIn, StockEntry
from app.services.common import conflict_from
from app.services.sample_menu import SAMPLE_INGREDIENTS, SAMPLE_RECIPES

DISPLAY = {"g": ("kg", 1000), "ml": ("litre", 1000), "pc": ("piece", 1)}
MAX_INGREDIENTS = 500
_CURRENT_COST = object()  # sentinel: snapshot the ingredient's current cost


# ---------- cost conversions: ₹ per kg/litre/piece <-> paise per base unit ----------

def cost_to_paise_per_unit(cost_rupees: Decimal, base_unit: str) -> Decimal:
    return (Decimal(cost_rupees) * 100 / DISPLAY[base_unit][1]).quantize(Decimal("0.0001"))


def paise_per_unit_to_cost(paise: Decimal | None, base_unit: str) -> str | None:
    if paise is None:
        return None
    return f"{(paise * DISPLAY[base_unit][1] / 100).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}"


def ingredient_out(i: Ingredient) -> dict:
    return {
        "id": i.id,
        "name": i.name,
        "base_unit": i.base_unit,
        "display_unit": DISPLAY[i.base_unit][0],
        "stock": i.stock_cached,
        "reorder_level": i.reorder_level,
        "low_stock": i.stock_cached <= i.reorder_level,
        "cost": paise_per_unit_to_cost(i.cost_per_unit_paise, i.base_unit),
        "archived": i.archived,
    }


async def _commit(p: Principal) -> None:
    try:
        await p.session.commit()
    except IntegrityError as exc:
        await p.session.rollback()
        raise conflict_from(exc) from None


async def _ingredient(p: Principal, ingredient_id: UUID, lock: bool = False) -> Ingredient:
    stmt = select(Ingredient).where(Ingredient.id == ingredient_id, Ingredient.restaurant_id == p.restaurant_id)
    if lock:
        stmt = stmt.with_for_update()
    ing = await p.session.scalar(stmt)
    if not ing:
        raise not_found("Ingredient")
    return ing


def _move(
    db: AsyncSession, ing: Ingredient, change: int, reason: str, *, user_id: UUID | None,
    bill_id: UUID | None = None, note: str | None = None, key: str | None = None,
    unit_cost: Decimal | None | object = _CURRENT_COST,
) -> None:
    """The ONLY way stock changes. Caller holds the ingredient row lock and commits."""
    db.add(StockMovement(
        restaurant_id=ing.restaurant_id, ingredient_id=ing.id, change_qty=change, reason=reason,
        unit_cost_paise=ing.cost_per_unit_paise if unit_cost is _CURRENT_COST else unit_cost,
        ref_bill_id=bill_id, note=note, idempotency_key=key, created_by=user_id,
    ))
    ing.stock_cached += change


# ---------- ingredients ----------

async def list_ingredients(p: Principal, include_archived: bool = False) -> list[dict]:
    stmt = select(Ingredient).where(Ingredient.restaurant_id == p.restaurant_id)
    if not include_archived:
        stmt = stmt.where(Ingredient.archived.is_(False))
    return [ingredient_out(i) for i in await p.session.scalars(stmt.order_by(Ingredient.name))]


async def create_ingredient(p: Principal, data: IngredientCreate) -> dict:
    count = await p.session.scalar(
        select(func.count()).select_from(Ingredient).where(Ingredient.restaurant_id == p.restaurant_id)
    )
    if count >= MAX_INGREDIENTS:
        raise AppError(422, "LIMIT_REACHED", f"A restaurant can have at most {MAX_INGREDIENTS} ingredients")
    ing = Ingredient(
        restaurant_id=p.restaurant_id, name=data.name, base_unit=data.base_unit, reorder_level=data.reorder_level,
        cost_per_unit_paise=cost_to_paise_per_unit(data.cost, data.base_unit) if data.cost is not None else None,
    )
    p.session.add(ing)
    try:
        await p.session.flush()
    except IntegrityError as exc:
        await p.session.rollback()
        raise conflict_from(exc) from None
    if data.opening_stock:
        _move(p.session, ing, data.opening_stock, "opening", user_id=p.user.id)
    await _commit(p)
    return ingredient_out(ing)


async def update_ingredient(p: Principal, ingredient_id: UUID, data: IngredientUpdate) -> dict:
    ing = await _ingredient(p, ingredient_id)
    changes = data.model_dump(exclude_unset=True)
    if "cost" in changes:
        cost = changes.pop("cost")
        ing.cost_per_unit_paise = cost_to_paise_per_unit(cost, ing.base_unit) if cost is not None else None
    for key, value in changes.items():
        if value is not None:
            setattr(ing, key, value)
    await _commit(p)
    return ingredient_out(ing)


# ---------- stock entries ----------

async def stock_entry(p: Principal, kind: str, data: StockEntry) -> dict:
    """kind: purchase (+qty), waste (-qty) or count (set to qty). Idempotent with idempotency_key."""
    if data.idempotency_key:
        existing = await p.session.scalar(select(StockMovement).where(
            StockMovement.restaurant_id == p.restaurant_id, StockMovement.idempotency_key == data.idempotency_key
        ))
        if existing:
            return ingredient_out(await _ingredient(p, existing.ingredient_id))
    ing = await _ingredient(p, data.ingredient_id, lock=True)
    if kind in ("purchase", "waste") and data.quantity == 0:
        raise AppError(422, "INVALID_QUANTITY", "Quantity must be more than 0")
    if kind == "purchase" and data.cost is not None:
        ing.cost_per_unit_paise = cost_to_paise_per_unit(data.cost, ing.base_unit)
    change = {"purchase": data.quantity, "waste": -data.quantity, "count": data.quantity - ing.stock_cached}[kind]
    if change == 0 and kind == "count":
        await p.session.commit()
        return ingredient_out(ing)
    _move(p.session, ing, change, kind, user_id=p.user.id, note=data.note, key=data.idempotency_key)
    try:
        await p.session.commit()
    except IntegrityError:  # same idempotency key raced in: return the stored result
        await p.session.rollback()
        return ingredient_out(await _ingredient(p, data.ingredient_id))
    return ingredient_out(ing)


async def list_movements(p: Principal, ingredient_id: UUID | None = None, limit: int = 100) -> list[dict]:
    stmt = (
        select(StockMovement, Ingredient)
        .join(Ingredient, Ingredient.id == StockMovement.ingredient_id)
        .where(StockMovement.restaurant_id == p.restaurant_id)
        .order_by(StockMovement.created_at.desc())
        .limit(limit)
    )
    if ingredient_id:
        stmt = stmt.where(StockMovement.ingredient_id == ingredient_id)
    return [
        {"id": m.id, "ingredient_id": i.id, "ingredient_name": i.name, "base_unit": i.base_unit,
         "change_qty": m.change_qty, "reason": m.reason, "ref_bill_id": m.ref_bill_id, "note": m.note,
         "created_at": m.created_at}
        for m, i in (await p.session.execute(stmt)).all()
    ]


async def rebuild_stock(p: Principal) -> int:
    """Recompute every cached total from the ledger. Returns how many were wrong (should be 0)."""
    totals = dict((await p.session.execute(
        select(StockMovement.ingredient_id, func.coalesce(func.sum(StockMovement.change_qty), 0))
        .where(StockMovement.restaurant_id == p.restaurant_id)
        .group_by(StockMovement.ingredient_id)
    )).all())
    fixed = 0
    for ing in await p.session.scalars(
        select(Ingredient).where(Ingredient.restaurant_id == p.restaurant_id).with_for_update()
    ):
        right = int(totals.get(ing.id, 0))
        if ing.stock_cached != right:
            ing.stock_cached, fixed = right, fixed + 1
    await p.session.commit()
    return fixed


# ---------- recipes ----------

async def _dish(p: Principal, dish_id: UUID) -> Dish:
    dish = await p.session.scalar(select(Dish).where(Dish.id == dish_id, Dish.restaurant_id == p.restaurant_id))
    if not dish:
        raise not_found("Dish")
    return dish


def _recipe_out(dish: Dish, rows: list[tuple[RecipeLine, Ingredient]]) -> dict:
    incomplete = any(i.cost_per_unit_paise is None for _, i in rows)
    cost = sum((r.quantity * i.cost_per_unit_paise for r, i in rows if i.cost_per_unit_paise is not None),
               Decimal(0))
    return {
        "dish_id": dish.id,
        "dish_name": dish.name,
        "lines": [{"ingredient_id": i.id, "ingredient_name": i.name, "base_unit": i.base_unit,
                   "quantity": r.quantity} for r, i in rows],
        "cost_per_serving": None if incomplete or not rows else f"{(cost / 100).quantize(Decimal('0.01'))}",
        "cost_incomplete": incomplete or not rows,
    }


async def _recipe_rows(db: AsyncSession, restaurant_id: UUID, dish_ids: list[UUID]):
    return (await db.execute(
        select(RecipeLine, Ingredient)
        .join(Ingredient, Ingredient.id == RecipeLine.ingredient_id)
        .where(RecipeLine.restaurant_id == restaurant_id, RecipeLine.dish_id.in_(dish_ids))
        .order_by(Ingredient.name)
    )).all()


async def list_recipes(p: Principal) -> list[dict]:
    dishes = (await p.session.scalars(
        select(Dish).where(Dish.restaurant_id == p.restaurant_id, Dish.archived.is_(False)).order_by(Dish.name)
    )).all()
    by_dish = defaultdict(list)
    for r, i in await _recipe_rows(p.session, p.restaurant_id, [d.id for d in dishes]):
        by_dish[r.dish_id].append((r, i))
    return [_recipe_out(d, by_dish[d.id]) for d in dishes]


async def get_recipe(p: Principal, dish_id: UUID) -> dict:
    dish = await _dish(p, dish_id)
    return _recipe_out(dish, list(await _recipe_rows(p.session, p.restaurant_id, [dish.id])))


async def put_recipe(p: Principal, dish_id: UUID, data: RecipeIn) -> dict:
    """Replaces the dish's recipe. Every ingredient must belong to this restaurant."""
    dish = await _dish(p, dish_id)
    ids = [line.ingredient_id for line in data.lines]
    if len(ids) != len(set(ids)):
        raise AppError(422, "DUPLICATE_INGREDIENT", "Each ingredient can appear once in a recipe")
    if ids:
        found = set((await p.session.scalars(select(Ingredient.id).where(
            Ingredient.restaurant_id == p.restaurant_id, Ingredient.id.in_(ids)
        ))).all())
        if found != set(ids):
            raise not_found("Ingredient")
    for old in await p.session.scalars(select(RecipeLine).where(
        RecipeLine.restaurant_id == p.restaurant_id, RecipeLine.dish_id == dish.id
    )):
        await p.session.delete(old)
    await p.session.flush()
    p.session.add_all([
        RecipeLine(restaurant_id=p.restaurant_id, dish_id=dish.id, ingredient_id=line.ingredient_id,
                   quantity=line.quantity)
        for line in data.lines
    ])
    await _commit(p)
    return await get_recipe(p, dish_id)


async def load_sample_recipes(p: Principal) -> dict:
    """§9.2 ingredient master + §9.1 recipes for sample dishes that exist. Never overwrites a recipe."""
    have = {i.name: i for i in await p.session.scalars(
        select(Ingredient).where(Ingredient.restaurant_id == p.restaurant_id)
    )}
    created_ing = 0
    for name, unit in SAMPLE_INGREDIENTS:
        if name not in have:
            have[name] = Ingredient(restaurant_id=p.restaurant_id, name=name, base_unit=unit)
            p.session.add(have[name])
            created_ing += 1
    await p.session.flush()
    dishes = {d.name: d for d in await p.session.scalars(
        select(Dish).where(Dish.restaurant_id == p.restaurant_id, Dish.name.in_(list(SAMPLE_RECIPES)))
    )}
    with_recipe = set((await p.session.scalars(select(RecipeLine.dish_id).where(
        RecipeLine.restaurant_id == p.restaurant_id
    ))).all())
    created_rec = 0
    for dish_name, lines in SAMPLE_RECIPES.items():
        dish = dishes.get(dish_name)
        if not dish or dish.id in with_recipe:
            continue
        p.session.add_all([
            RecipeLine(restaurant_id=p.restaurant_id, dish_id=dish.id, ingredient_id=have[ing].id, quantity=qty)
            for ing, qty in lines
        ])
        created_rec += 1
    await _commit(p)
    return {"ingredients_created": created_ing, "recipes_created": created_rec}


# ---------- auto-depletion (called inside the billing transaction) ----------

async def deduct_for_sale(
    db: AsyncSession, restaurant_id: UUID, bill_id: UUID, sold: dict[tuple[UUID, str], int], user_id: UUID | None
) -> None:
    """Blueprint §6.6 option A: finalizing a bill deducts recipe quantities x dishes sold.

    `sold` maps (dish_id, portion) -> quantity. Recipes are per FULL portion; Half uses 1/2 and Quarter 1/4
    of every ingredient (v3 §3A.2). Totals are summed exactly per ingredient, then rounded to whole base units.
    Ingredient rows are locked in id order (no deadlocks between two cashiers). Stock may go negative:
    the screen flags it red instead of blocking the cashier (§9.4).
    """
    dishes = list({dish_id for dish_id, _ in sold})
    per_dish: dict[UUID, Fraction] = defaultdict(Fraction)  # dish -> number of FULL portions sold
    for (dish_id, portion), qty in sold.items():
        num, den = PORTIONS[portion]
        per_dish[dish_id] += Fraction(qty * num, den)
    exact: dict[UUID, Fraction] = defaultdict(Fraction)
    for line, _ in await _recipe_rows(db, restaurant_id, dishes):
        exact[line.ingredient_id] += line.quantity * per_dish[line.dish_id]
    need = {ing: int((amount + Fraction(1, 2)) // 1) for ing, amount in exact.items()}  # round half up
    need = {ing: q for ing, q in need.items() if q}
    if not need:
        return
    ingredients = (await db.scalars(
        select(Ingredient)
        .where(Ingredient.restaurant_id == restaurant_id, Ingredient.id.in_(list(need)))
        .order_by(Ingredient.id)
        .with_for_update()
    )).all()
    for ing in ingredients:
        _move(db, ing, -need[ing.id], "sale", user_id=user_id, bill_id=bill_id)


async def reverse_for_bill(db: AsyncSession, restaurant_id: UUID, bill_id: UUID, user_id: UUID | None) -> None:
    """Voided bill: write reversal rows at the original cost, never delete (§9.4)."""
    sales = (await db.scalars(select(StockMovement).where(
        StockMovement.restaurant_id == restaurant_id, StockMovement.ref_bill_id == bill_id,
        StockMovement.reason == "sale",
    ))).all()
    if not sales:
        return
    ingredients = {i.id: i for i in await db.scalars(
        select(Ingredient)
        .where(Ingredient.id.in_([m.ingredient_id for m in sales]))
        .order_by(Ingredient.id)
        .with_for_update()
    )}
    for m in sales:
        _move(db, ingredients[m.ingredient_id], -m.change_qty, "reversal", user_id=user_id, bill_id=bill_id,
              unit_cost=m.unit_cost_paise, note="bill voided")
