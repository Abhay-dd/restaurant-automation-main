"""Per-restaurant settings for review requests, loyalty tiers and CRM data hygiene (one row per restaurant)."""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow

TIERS = ("member", "regular", "elite")  # ascending


class CrmSettings(Base):
    __tablename__ = "crm_settings"

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"), primary_key=True)
    review_url: Mapped[str | None] = mapped_column(String(500))
    review_enabled: Mapped[bool] = mapped_column(default=False)
    review_message: Mapped[str | None] = mapped_column(String(500))
    review_every_days: Mapped[int] = mapped_column(default=30)
    loyalty_enabled: Mapped[bool] = mapped_column(default=False)
    loyalty_window_days: Mapped[int] = mapped_column(default=90)
    elite_label: Mapped[str] = mapped_column(String(30), default="Gold")
    elite_min_visits: Mapped[int] = mapped_column(default=4)
    regular_label: Mapped[str] = mapped_column(String(30), default="Silver")
    regular_min_visits: Mapped[int] = mapped_column(default=2)
    elite_advance_message: Mapped[str | None] = mapped_column(String(500))
    elite_maintain_message: Mapped[str | None] = mapped_column(String(500))
    regular_advance_message: Mapped[str | None] = mapped_column(String(500))
    regular_maintain_message: Mapped[str | None] = mapped_column(String(500))
    maintain_every_days: Mapped[int] = mapped_column(default=30)
    hygiene_window_months: Mapped[int] = mapped_column(default=3)
    hygiene_max_visits: Mapped[int] = mapped_column(default=1)
    hygiene_sweep_days: Mapped[int] = mapped_column(default=7)
    hygiene_last_sweep_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
