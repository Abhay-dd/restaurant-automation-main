"""WhatsApp delivery webhooks + manager directives to staff

Revision ID: 007
Revises: 006
Create Date: 2026-12-07
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, UUID

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "directives",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", UUID(as_uuid=True), sa.ForeignKey("restaurants.id"), nullable=False, index=True),
        sa.Column("message", sa.String(1000), nullable=False),
        sa.Column("priority", sa.String(8), nullable=False, server_default="normal"),
        sa.Column("target_roles", ARRAY(sa.String(10)), nullable=False, server_default="{}"),
        sa.Column("target_user_ids", ARRAY(UUID(as_uuid=True)), nullable=False, server_default="{}"),
        sa.Column("on_duty_only", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("send_whatsapp", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("priority IN ('normal','urgent')", name="ck_directive_priority"),
    )
    op.create_table(
        "directive_recipients",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", UUID(as_uuid=True), sa.ForeignKey("restaurants.id"), nullable=False),
        sa.Column("directive_id", UUID(as_uuid=True), sa.ForeignKey("directives.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("directive_id", "user_id", name="uq_directive_recipient"),
    )
    op.create_index("ix_directive_recipients_user", "directive_recipients", ["restaurant_id", "user_id"])

    op.add_column("whatsapp_messages", sa.Column("directive_id", UUID(as_uuid=True),
                                                 sa.ForeignKey("directives.id", ondelete="CASCADE"), index=True))
    op.add_column("whatsapp_messages", sa.Column("recipient_user_id", UUID(as_uuid=True),
                                                 sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("whatsapp_messages", sa.Column("status_updated_at", sa.DateTime(timezone=True)))
    op.create_index("ix_wa_provider_message_id", "whatsapp_messages", ["provider_message_id"])
    # One message row belongs to exactly one pipeline: bills (cashier), campaigns (marketing), directives (staff).
    op.create_check_constraint(
        "ck_wa_kind_payload", "whatsapp_messages",
        "(kind = 'bill' AND bill_id IS NOT NULL AND campaign_id IS NULL AND directive_id IS NULL)"
        " OR (kind = 'campaign' AND campaign_id IS NOT NULL AND bill_id IS NULL AND directive_id IS NULL)"
        " OR (kind = 'directive' AND directive_id IS NOT NULL AND recipient_user_id IS NOT NULL"
        "     AND bill_id IS NULL AND campaign_id IS NULL)",
    )
    op.create_check_constraint(
        "ck_wa_status", "whatsapp_messages",
        "status IN ('queued','sent','delivered','read','failed','skipped')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_wa_status", "whatsapp_messages")
    op.drop_constraint("ck_wa_kind_payload", "whatsapp_messages")
    op.drop_index("ix_wa_provider_message_id", "whatsapp_messages")
    op.drop_column("whatsapp_messages", "status_updated_at")
    op.drop_column("whatsapp_messages", "recipient_user_id")
    op.drop_column("whatsapp_messages", "directive_id")
    op.drop_table("directive_recipients")
    op.drop_table("directives")
