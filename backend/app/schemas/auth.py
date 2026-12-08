from uuid import UUID

from pydantic import Field

from app.schemas.common import Out, Strict


class LoginIn(Strict):
    identifier: str = Field(min_length=1, max_length=255, description="email, username or phone")
    password: str = Field(min_length=1, max_length=128)
    restaurant_slug: str | None = Field(default=None, max_length=60)


class ChangePasswordIn(Strict):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class ProfileUpdate(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    phone: str | None = None


class UserBrief(Out):
    id: UUID
    name: str
    email: str | None
    phone: str | None


class RestaurantBrief(Out):
    id: UUID
    name: str
    slug: str


class GroupBrief(Out):
    id: UUID
    name: str


class SessionOut(Out):
    user: UserBrief
    role: str
    restaurant: RestaurantBrief | None
    group: GroupBrief | None
    on_duty: bool | None = None  # caller's own shift status (None for super admin)


class OutletChoice(Out):
    """An outlet of the caller's own chain where they hold an active membership (outlet switcher)."""

    id: UUID
    name: str
    slug: str
    role: str
    current: bool


class SwitchOutletIn(Strict):
    restaurant_id: UUID
