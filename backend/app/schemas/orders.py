from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import Out, Strict

Portion = Literal["quarter", "half", "full"]


class OrderItemIn(Strict):
    """Guests and waiters send dish ids, portions and quantities only: never prices (hard rule 2)."""

    dish_id: UUID
    portion: Portion = "full"
    quantity: int = Field(gt=0, le=50)
    note: str | None = Field(default=None, max_length=200)


class GuestOrderIn(Strict):
    items: list[OrderItemIn] = Field(min_length=1, max_length=50)
    order_note: str | None = Field(default=None, max_length=200)
    idempotency_key: str = Field(min_length=8, max_length=64)


class StaffOrderIn(GuestOrderIn):
    table_id: UUID


class StatusChange(Strict):
    status: Literal["cooking", "ready", "served", "cancelled"]
    reason: str | None = Field(default=None, max_length=200)


class OrderItemOut(Out):
    dish_id: UUID | None
    name: str
    portion: str
    quantity: int
    note: str | None
    unit_price: str | None = None
    line_total: str | None = None


class OrderOut(Out):
    id: UUID
    table_id: UUID
    table_label: str
    source: str
    status: str
    order_note: str | None
    waiter_id: UUID | None
    created_at: datetime
    ready_at: datetime | None
    minutes_waiting: int
    items: list[OrderItemOut]
    total: str | None = None


class GuestOrderOut(OrderOut):
    tracking_token: str


class TableOrdersOut(Out):
    table_id: UUID
    table_label: str
    orders: list[dict]
    billable_total: str


class OpenTableOut(Out):
    table_id: UUID
    table_label: str
    orders: int
    billable_orders: int
    total: str


class ReadyFeedOut(Out):
    now: datetime
    ready: list[OrderOut]
