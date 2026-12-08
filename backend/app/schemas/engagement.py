from datetime import datetime
from typing import Literal
from urllib.parse import urlparse
from uuid import UUID

from pydantic import Field, StrictBool, field_validator, model_validator

from app.schemas.common import Out, Strict

# Review links may only point at Google (the message goes out in the restaurant's name: no arbitrary links).
GOOGLE_HOSTS = ("g.page", "g.co", "goo.gl", "maps.app.goo.gl", "google.com", "google.co.in")

Msg = str | None


class CrmSettingsIn(Strict):
    review_url: str | None = Field(default=None, max_length=500)
    review_enabled: StrictBool = False
    review_message: Msg = Field(default=None, max_length=500)
    review_every_days: int = Field(default=30, ge=1, le=365)
    loyalty_enabled: StrictBool = False
    loyalty_window_days: int = Field(default=90, ge=30, le=365)
    elite_label: str = Field(default="Gold", min_length=2, max_length=30)
    elite_min_visits: int = Field(default=4, ge=3, le=100)
    regular_label: str = Field(default="Silver", min_length=2, max_length=30)
    regular_min_visits: int = Field(default=2, ge=2, le=99)
    elite_advance_message: Msg = Field(default=None, max_length=500)
    elite_maintain_message: Msg = Field(default=None, max_length=500)
    regular_advance_message: Msg = Field(default=None, max_length=500)
    regular_maintain_message: Msg = Field(default=None, max_length=500)
    maintain_every_days: int = Field(default=30, ge=7, le=365)
    hygiene_window_months: int = Field(default=3, ge=3, le=5)
    hygiene_max_visits: int = Field(default=1, ge=1, le=3)
    hygiene_sweep_days: Literal[1, 7, 30] = 7

    @field_validator("review_url")
    @classmethod
    def google_link(cls, v: str | None) -> str | None:
        if not v:
            return None
        u = urlparse(v)
        host = (u.hostname or "").lower()
        if u.scheme != "https" or not any(host == h or host.endswith("." + h) for h in GOOGLE_HOSTS):
            raise ValueError("Use your Google Business Profile review link (https://g.page/r/… or a google.com link)")
        return v

    @field_validator("review_message", "elite_advance_message", "elite_maintain_message",
                     "regular_advance_message", "regular_maintain_message")
    @classmethod
    def blank_is_none(cls, v: str | None) -> str | None:
        return v or None

    @model_validator(mode="after")
    def consistent(self):
        if self.elite_min_visits <= self.regular_min_visits:
            raise ValueError(f"{self.elite_label} must need more visits than {self.regular_label}")
        if self.review_enabled and not self.review_url:
            raise ValueError("Add the Google review link before turning review requests on")
        return self


class CrmSettingsOut(CrmSettingsIn):
    model_config = {"from_attributes": True, "extra": "ignore"}
    hygiene_last_sweep_at: datetime | None = None
    hygiene_next_sweep_at: datetime | None = None
    review_preview: str
    whatsapp_configured: bool


class TierCustomer(Out):
    id: UUID
    name: str | None
    phone: str
    visits: int
    tier: str
    stored_tier: str
    whatsapp_opt_in: bool
    last_visit: datetime | None


class LoyaltyOut(Out):
    window_days: int
    top_decile_visits: int | None
    elite_needs: int
    regular_needs: int
    counts: dict[str, int]
    labels: dict[str, str]
    customers: list[TierCustomer]
    rewards_sent_30d: int


class FlaggedCustomer(Out):
    id: UUID
    name: str | None
    phone: str
    visit_count: int
    first_visit: datetime | None
    last_visit: datetime | None
    total_spend: str
    whatsapp_opt_in: bool
    flagged_at: datetime


class HygieneOut(Out):
    window_months: int
    max_visits: int
    sweep_days: int
    last_sweep_at: datetime | None
    next_sweep_at: datetime | None
    flagged: list[FlaggedCustomer]


class SweepOut(Out):
    flagged: int
    cleared: int


class PurgeIn(Strict):
    customer_ids: list[UUID] = Field(default_factory=list, max_length=1000)
    all_flagged: StrictBool = False


class PurgeOut(Out):
    purged: int
