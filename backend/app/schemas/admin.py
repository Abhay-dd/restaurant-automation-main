from datetime import datetime
from uuid import UUID

from pydantic import EmailStr, Field, StrictBool

from app.schemas.common import Out, Strict
from app.schemas.staff import USERNAME

SLUG = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


class GroupCreate(Strict):
    name: str = Field(min_length=1, max_length=120)


class StatusChange(Strict):
    """Force-stop (active=false) or reactivate, with an optional reason for the record."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    active: StrictBool | None = None
    reason: str | None = Field(default=None, max_length=255)


class GroupOut(Out):
    id: UUID
    name: str
    active: bool
    status_reason: str | None
    status_changed_at: datetime | None
    created_at: datetime


class OwnerIn(Strict):
    name: str = Field(min_length=1, max_length=120)
    username: str = Field(pattern=USERNAME)
    password: str = Field(min_length=8, max_length=128)
    email: EmailStr | None = None
    phone: str | None = None


class RestaurantCreate(Strict):
    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=2, max_length=60, pattern=SLUG)
    group_id: UUID | None = Field(default=None, description="omit to create a new single-outlet group")
    phone: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=255)
    owner: OwnerIn


class RestaurantUpdate(StatusChange):
    phone: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=255)


class OwnerOut(Out):
    user_id: UUID
    name: str
    username: str
    email: str | None
    phone: str | None
    active: bool


class RestaurantOut(Out):
    id: UUID
    group_id: UUID
    group_name: str
    group_active: bool
    name: str
    slug: str
    phone: str | None
    address: str | None
    active: bool
    status_reason: str | None
    status_changed_at: datetime | None
    created_at: datetime


class RestaurantDetail(RestaurantOut):
    owners: list[OwnerOut]


class OwnerPasswordReset(Strict):
    password: str = Field(min_length=8, max_length=128)
    user_id: UUID | None = Field(default=None, description="required when the restaurant has several owners")
