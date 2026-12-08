from datetime import datetime
from uuid import UUID

from pydantic import EmailStr, Field, StrictBool

from app.models import Role
from app.schemas.common import Out, Strict

USERNAME = r"^[a-zA-Z0-9._-]{3,40}$"


class StaffCreate(Strict):
    name: str = Field(min_length=1, max_length=120)
    username: str = Field(pattern=USERNAME)
    password: str = Field(min_length=8, max_length=128)
    role: Role
    phone: str | None = None
    email: EmailStr | None = None


class StaffUpdate(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    phone: str | None = None
    role: Role | None = None
    active: StrictBool | None = None


class DutyUpdate(Strict):
    on_duty: StrictBool


class PasswordReset(Strict):
    password: str = Field(min_length=8, max_length=128)


class StaffOut(Out):
    user_id: UUID
    name: str
    username: str
    email: str | None
    phone: str | None
    role: Role
    active: bool
    on_duty: bool
    on_duty_changed_at: datetime | None
    last_login_at: datetime | None = None
    created_at: datetime


class ShiftOut(Out):
    user_id: UUID
    name: str
    status: str
    changed_by: UUID | None
    changed_at: datetime
