import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPk
from app.models.group import Group


class Restaurant(UUIDPk, Timestamps, Base):
    __tablename__ = "restaurants"
    __table_args__ = (UniqueConstraint("group_id", "id", name="uq_restaurant_group_id"),)  # same-chain FKs

    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    phone: Mapped[str | None] = mapped_column(String(20))
    address: Mapped[str | None] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(default=True)
    status_reason: Mapped[str | None] = mapped_column(String(255))
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Subscription record (blueprint §4.3). Recorded only: stopping stays manual (decision 6: manual first).
    subscription_plan: Mapped[str | None] = mapped_column(String(40))
    paid_until: Mapped[date | None] = mapped_column(Date)
    last_export_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # bill export before a purge
    subscription_note: Mapped[str | None] = mapped_column(String(255))
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    # CRM cohort threshold: customers with this many visits or more in a period are "frequent" (v3 §4A).
    crm_frequent_min: Mapped[int] = mapped_column(default=3)

    group: Mapped[Group] = relationship(lazy="joined")
