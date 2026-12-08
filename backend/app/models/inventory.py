"""Inventory + food (blueprint §5.4, §9). Quantities are whole numbers in base units: g, ml or pc."""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Index, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk, utcnow

BASE_UNITS = ("g", "ml", "pc")
STOCK_REASONS = ("sale", "purchase", "waste", "count", "reversal", "opening")


class Ingredient(UUIDPk, Timestamps, Base):
    __tablename__ = "ingredients"
    __table_args__ = (UniqueConstraint("restaurant_id", "name", name="uq_ingredient_restaurant_name"),)

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    base_unit: Mapped[str] = mapped_column(String(2))
    # Cache of SUM(stock_movements.change_qty); always rebuildable from the ledger (hard rule 6).
    stock_cached: Mapped[int] = mapped_column(default=0)
    reorder_level: Mapped[int] = mapped_column(default=0)
    # Paise per ONE base unit (per g / ml / pc). Fractional (₹90/kg = 9 paise/g, ₹45/kg = 4.5). NULL = unknown.
    cost_per_unit_paise: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    archived: Mapped[bool] = mapped_column(default=False)


class RecipeLine(UUIDPk, Base):
    """One ingredient of one dish, per serving."""

    __tablename__ = "recipe_lines"
    __table_args__ = (UniqueConstraint("dish_id", "ingredient_id", name="uq_recipe_dish_ingredient"),)

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"), index=True)
    dish_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dishes.id", ondelete="CASCADE"), index=True)
    ingredient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingredients.id"))
    quantity: Mapped[int]


class StockMovement(UUIDPk, Base):
    """Append-only stock ledger: a DB trigger blocks UPDATE and DELETE (hard rule 6)."""

    __tablename__ = "stock_movements"
    __table_args__ = (
        Index("ix_stock_restaurant_ingredient", "restaurant_id", "ingredient_id"),
        UniqueConstraint("restaurant_id", "idempotency_key", name="uq_stock_idempotency"),
    )

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"))
    ingredient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingredients.id"))
    change_qty: Mapped[int]
    reason: Mapped[str] = mapped_column(String(10))
    # Cost snapshot at the time of the movement (paise per base unit) so COGS never changes afterwards.
    unit_cost_paise: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    ref_bill_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("bills.id"), index=True)
    note: Mapped[str | None] = mapped_column(String(200))
    idempotency_key: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
