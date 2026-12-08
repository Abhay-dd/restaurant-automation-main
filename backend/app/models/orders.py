"""Orders (blueprint v3 §3A/§3B): guest QR or waiter, portions, notes, kitchen statuses."""
import secrets
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, UUIDPk, utcnow

PORTIONS = {"quarter": (1, 4), "half": (1, 2), "full": (1, 1)}  # recipe scale factor as a fraction
ORDER_STATUSES = ("pending", "cooking", "ready", "served", "paid", "cancelled")


class Order(UUIDPk, Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "idempotency_key", name="uq_order_idempotency"),
        Index("ix_orders_restaurant_status", "restaurant_id", "status"),
        Index("ix_orders_restaurant_table", "restaurant_id", "table_id"),
    )

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"))
    table_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dining_tables.id"))
    source: Mapped[str] = mapped_column(String(6))  # guest | waiter
    status: Mapped[str] = mapped_column(String(10), default="pending")
    order_note: Mapped[str | None] = mapped_column(String(200))
    # Waiter who owns the table for this order (who placed it); NULL for guest orders -> all online waiters.
    waiter_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    public_token: Mapped[str] = mapped_column(String(32), unique=True, default=lambda: secrets.token_urlsafe(16))
    idempotency_key: Mapped[str] = mapped_column(String(64))
    bill_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("bills.id"), index=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    cooking_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    served_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    items: Mapped[list["OrderItem"]] = relationship(lazy="selectin", order_by="OrderItem.position")


class OrderItem(UUIDPk, Base):
    """Name and price copied at order time (hard rule 3)."""

    __tablename__ = "order_items"

    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"))
    dish_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("dishes.id", ondelete="SET NULL"))
    position: Mapped[int] = mapped_column(default=0)
    name: Mapped[str] = mapped_column(String(120))
    portion: Mapped[str] = mapped_column(String(8), default="full")
    unit_price_paise: Mapped[int]
    quantity: Mapped[int]
    note: Mapped[str | None] = mapped_column(String(200))
