import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, LargeBinary, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk, utcnow


class Category(UUIDPk, Timestamps, Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("restaurant_id", "name", name="uq_category_restaurant_name"),)

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    sort_order: Mapped[int] = mapped_column(default=0)
    archived: Mapped[bool] = mapped_column(default=False)


class Media(UUIDPk, Base):
    """An uploaded dish photo (JPEG/PNG/WebP, checked and re-encoded with Pillow). Served publicly by its
    unguessable id at /api/v1/public/media/<id>."""

    __tablename__ = "media"

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"), index=True)
    content_type: Mapped[str] = mapped_column(String(20))
    size_bytes: Mapped[int]
    width: Mapped[int]
    height: Mapped[int]
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Dish(UUIDPk, Timestamps, Base):
    """Money is integer paise (hard rule 2). `available=False` = sold out today; `archived` = off the menu."""

    __tablename__ = "dishes"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "name", name="uq_dish_restaurant_name"),
        Index("ix_dishes_restaurant_category", "restaurant_id", "category_id"),
    )

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"), index=True)
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("categories.id"))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(300))
    price_paise: Mapped[int]  # the Full portion
    # Optional smaller portions (blueprint v3 §3A). NULL = not sold in that size.
    price_half_paise: Mapped[int | None]
    price_quarter_paise: Mapped[int | None]
    veg: Mapped[bool] = mapped_column(default=False)
    available: Mapped[bool] = mapped_column(default=True)
    # Kitchen "out of stock" for one size only (e.g. Half is out, Full is still sold).
    sold_out_portions: Mapped[list[str]] = mapped_column(ARRAY(String(8)), default=list)
    archived: Mapped[bool] = mapped_column(default=False)
    sort_order: Mapped[int] = mapped_column(default=0)
    # An uploaded photo (/api/v1/public/media/<id>) or an external http(s) image link.
    image_url: Mapped[str | None] = mapped_column(String(500))
