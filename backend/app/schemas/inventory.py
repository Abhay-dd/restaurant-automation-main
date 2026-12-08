from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, StrictBool

from app.schemas.common import Out, Strict

Unit = Literal["g", "ml", "pc"]
QTY = Field(gt=0, le=10_000_000, description="whole base units (g, ml or pc)")


class IngredientCreate(Strict):
    name: str = Field(min_length=1, max_length=80)
    base_unit: Unit
    reorder_level: int = Field(default=0, ge=0, le=10_000_000)
    cost: Decimal | None = Field(default=None, ge=0, le=1_000_000, description="₹ per kg, litre or piece")
    opening_stock: int = Field(default=0, ge=0, le=10_000_000)


class IngredientUpdate(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    reorder_level: int | None = Field(default=None, ge=0, le=10_000_000)
    cost: Decimal | None = Field(default=None, ge=0, le=1_000_000, description="₹ per kg, litre or piece")
    archived: StrictBool | None = None


class IngredientOut(Out):
    id: UUID
    name: str
    base_unit: str
    display_unit: str  # kg, litre or piece: the unit `cost` is quoted in
    stock: int
    reorder_level: int
    low_stock: bool
    cost: str | None  # rupees per display unit
    archived: bool


class StockEntry(Strict):
    """Purchase or waste: a quantity in base units. Count: the physical count (sets the stock)."""

    ingredient_id: UUID
    quantity: int = Field(ge=0, le=10_000_000)
    note: str | None = Field(default=None, max_length=200)
    cost: Decimal | None = Field(default=None, ge=0, le=1_000_000, description="purchase: new ₹ per kg/litre/pc")
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=64)


class MovementOut(Out):
    id: UUID
    ingredient_id: UUID
    ingredient_name: str
    base_unit: str
    change_qty: int
    reason: str
    ref_bill_id: UUID | None
    note: str | None
    created_at: datetime


class RecipeLineIn(Strict):
    ingredient_id: UUID
    quantity: int = QTY


class RecipeIn(Strict):
    lines: list[RecipeLineIn] = Field(max_length=40)


class RecipeLineOut(Out):
    ingredient_id: UUID
    ingredient_name: str
    base_unit: str
    quantity: int


class RecipeOut(Out):
    dish_id: UUID
    dish_name: str
    lines: list[RecipeLineOut]
    cost_per_serving: str | None  # rupees; None when an ingredient cost is missing
    cost_incomplete: bool


class SampleInventoryResult(Out):
    ingredients_created: int
    recipes_created: int
