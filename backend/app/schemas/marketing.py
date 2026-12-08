from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, HttpUrl

from app.schemas.common import Out, Strict

Cohort = Literal["one_time", "repeat", "frequent", "lapsed", "all"]


class ThresholdIn(Strict):
    frequent_min: int = Field(ge=2, le=100)


class CohortMember(Out):
    customer_id: UUID
    phone: str
    name: str | None
    visits: int
    spend: str
    lifetime_visits: int
    last_visit: datetime | None
    whatsapp_opt_in: bool


class CohortOut(Out):
    key: str
    label: str
    customers: int
    opted_in: int
    revenue: str
    average_spend: str
    visits: int
    members: list[CohortMember]


class CohortsOut(Out):
    start: date
    end: date
    frequent_min: int
    cohorts: list[CohortOut]


class CampaignIn(Strict):
    name: str = Field(min_length=2, max_length=120)
    cohort: Cohort
    period_start: date | None = None
    period_end: date | None = None
    message: str = Field(min_length=2, max_length=1000)
    media_url: HttpUrl | None = None  # a public https link to the image or PDF
    media_type: Literal["image", "document"] | None = None


class CampaignOut(Out):
    id: UUID
    name: str
    cohort: str
    message: str
    media_url: str | None
    media_type: str | None
    status: str
    created_at: datetime
    sent_at: datetime | None
    period_start: date
    period_end: date
    results: dict[str, int]
    audience: dict[str, int] | None = None
