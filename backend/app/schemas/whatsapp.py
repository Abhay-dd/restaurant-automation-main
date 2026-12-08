from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, StrictBool

from app.schemas.common import Out, Strict

FloorRole = Literal["waiter", "kitchen", "cashier"]


class BillMessageOut(Out):
    """Cashier feed: bill pipeline only."""

    message_id: UUID
    bill_id: UUID
    bill_no: str
    total: str
    phone: str
    status: str
    error: str | None
    sent_at: datetime
    status_updated_at: datetime | None


class DirectiveIn(Strict):
    """Conditions: (role in target_roles OR person in target_user_ids) AND (on duty, if on_duty_only)."""

    message: str = Field(min_length=2, max_length=1000)
    priority: Literal["normal", "urgent"] = "normal"
    target_roles: list[FloorRole] = Field(default_factory=list, max_length=3)
    target_user_ids: list[UUID] = Field(default_factory=list, max_length=100)
    on_duty_only: StrictBool = False
    send_whatsapp: StrictBool = True
    rule_id: UUID | None = None  # a saved routing rule: its conditions replace the ones above


class RoutingRuleIn(Strict):
    name: str = Field(min_length=2, max_length=80)
    target_roles: list[FloorRole] = Field(default_factory=list, max_length=3)
    target_user_ids: list[UUID] = Field(default_factory=list, max_length=100)
    on_duty_only: StrictBool = False


class RoutingRuleOut(Out):
    id: UUID
    name: str
    target_roles: list[str]
    target_user_ids: list[UUID]
    on_duty_only: bool
    created_at: datetime


class ApiKeyIn(Strict):
    api_key: str = Field(min_length=1, max_length=1000)


class WebhookInfo(Out):
    callback_url: str
    verify_token_set: bool
    app_secret_set: bool


class WhatsAppConfigOut(Out):
    """Never contains the key itself: only its last 4 characters."""

    configured: bool
    chain_name: str
    key_hint: str | None = None
    phone_number_id: str | None = None
    display_phone_number: str | None = None
    verified_name: str | None = None
    updated_at: datetime | None = None
    updated_by: str | None = None
    webhook: WebhookInfo
    health: str | None = None  # ok | failing (failing = every WhatsApp send of the chain is paused)
    checked_at: datetime | None = None
    failing_since: datetime | None = None
    failure_reason: str | None = None
    last_check_error: str | None = None  # Meta was unreachable at the last check (not a verdict)
    checks: list[str] | None = None  # the handshake steps passed (only in the save response)


class KeyAlertOut(Out):
    group_id: UUID
    name: str
    kind: str
    restaurants: list[str]
    failing_since: datetime | None = None
    reason: str | None = None
    checked_at: datetime | None = None


class RecipientPreview(Out):
    user_id: UUID
    name: str
    role: str
    on_duty: bool
    has_phone: bool


class DirectivePreviewOut(Out):
    recipients: list[RecipientPreview]
    whatsapp: int


class DirectiveRecipientOut(Out):
    user_id: UUID
    name: str
    role: str
    acknowledged_at: datetime | None
    whatsapp_status: str | None
    whatsapp_error: str | None


class DirectiveOut(Out):
    """Manager view."""

    id: UUID
    message: str
    priority: str
    created_at: datetime
    target_roles: list[str]
    target_user_ids: list[UUID]
    on_duty_only: bool
    send_whatsapp: bool
    rule_id: UUID | None = None
    recipients: list[DirectiveRecipientOut]


class InboxItemOut(Out):
    """Staff view: only their own copy. No recipient list, no delivery data."""

    id: UUID
    message: str
    priority: str
    created_at: datetime
    from_name: str | None
    acknowledged_at: datetime | None


class AckOut(Out):
    id: UUID
    acknowledged_at: datetime


class WhatsAppSendingStatus(Out):
    connected: bool
    reason: str | None = None
