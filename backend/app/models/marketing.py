"""WhatsApp messages (bills + campaigns) and marketing campaigns (blueprint v3 §3B.3, §4B)."""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, LargeBinary, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk, utcnow

COHORTS = ("one_time", "repeat", "frequent", "lapsed", "all")


class Campaign(UUIDPk, Timestamps, Base):
    __tablename__ = "campaigns"

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    cohort: Mapped[str] = mapped_column(String(10))
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    message: Mapped[str] = mapped_column(String(1000))
    media_url: Mapped[str | None] = mapped_column(String(500))
    media_type: Mapped[str | None] = mapped_column(String(8))  # image | document
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | sending | sent
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WhatsAppMessage(UUIDPk, Timestamps, Base):
    __tablename__ = "whatsapp_messages"
    __table_args__ = (Index("ix_wa_restaurant_phone_created", "restaurant_id", "phone", "created_at"),)

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"))
    kind: Mapped[str] = mapped_column(String(10))  # bill|campaign|directive|review|loyalty: one pipeline per row
    bill_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("bills.id"), index=True)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"),
                                                         index=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"))
    phone: Mapped[str] = mapped_column(String(10))
    # queued -> sent -> delivered -> read (webhook), or failed | skipped
    status: Mapped[str] = mapped_column(String(10), default="queued")
    provider_message_id: Mapped[str | None] = mapped_column(String(120), index=True)
    error: Mapped[str | None] = mapped_column(String(300))
    # kind = directive: the staff member it was sent to
    directive_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("directives.id", ondelete="CASCADE"),
                                                          index=True)
    recipient_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WhatsAppConfig(UUIDPk, Timestamps, Base):
    """The chain's WhatsApp Cloud API key: the single source of truth for every WhatsApp message of every
    restaurant in the chain. The key is stored encrypted (AES-GCM) and never returned by the API."""

    __tablename__ = "whatsapp_configs"

    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id"), unique=True)
    token_encrypted: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    token_last4: Mapped[str] = mapped_column(String(4))
    phone_number_id: Mapped[str] = mapped_column(String(40))
    display_phone_number: Mapped[str | None] = mapped_column(String(40))
    verified_name: Mapped[str | None] = mapped_column(String(120))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # health: "failing" = Meta rejected the key (re-check or send) -> every send of the chain is paused
    health: Mapped[str] = mapped_column(String(10), default="ok", server_default="ok")
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_reason: Mapped[str | None] = mapped_column(String(300))
    last_check_error: Mapped[str | None] = mapped_column(String(300))  # network trouble: not a verdict


class RoutingRule(UUIDPk, Base):
    """A saved recipient condition for directives, e.g. "Evening kitchen" = kitchen role, on duty only."""

    __tablename__ = "routing_rules"
    __table_args__ = (UniqueConstraint("restaurant_id", "name", name="uq_routing_rule_name"),)

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    target_roles: Mapped[list[str]] = mapped_column(ARRAY(String(10)), default=list)
    target_user_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(PgUUID(as_uuid=True)), default=list)
    on_duty_only: Mapped[bool] = mapped_column(default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Directive(UUIDPk, Base):
    """A manager's operational instruction to staff chosen by conditions (roles, on duty, named people)."""

    __tablename__ = "directives"

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"), index=True)
    message: Mapped[str] = mapped_column(String(1000))
    priority: Mapped[str] = mapped_column(String(8), default="normal")  # normal | urgent
    target_roles: Mapped[list[str]] = mapped_column(ARRAY(String(10)), default=list)
    target_user_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(PgUUID(as_uuid=True)), default=list)
    on_duty_only: Mapped[bool] = mapped_column(default=False)
    send_whatsapp: Mapped[bool] = mapped_column(default=True)
    rule_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("routing_rules.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DirectiveRecipient(UUIDPk, Base):
    """Who a directive was resolved to at send time; the in-app inbox and acknowledgement live here."""

    __tablename__ = "directive_recipients"
    __table_args__ = (UniqueConstraint("directive_id", "user_id", name="uq_directive_recipient"),)

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"))
    directive_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("directives.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(10))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
