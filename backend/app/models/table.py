import secrets
import uuid

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk


def new_table_token() -> str:
    """Unguessable token printed in the table QR code (about 96 bits)."""
    return secrets.token_urlsafe(12)


class DiningTable(UUIDPk, Timestamps, Base):
    """A restaurant table. `label` (T1) and `number` are for humans; the QR uses `public_token`."""

    __tablename__ = "dining_tables"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "number", name="uq_table_restaurant_number"),
        UniqueConstraint("restaurant_id", "label", name="uq_table_restaurant_label"),
    )

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"), index=True)
    number: Mapped[int]
    label: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(default=True)
    public_token: Mapped[str] = mapped_column(String(32), unique=True, default=new_table_token)
