"""WhatsApp API configuration (one encrypted key per chain) + saved routing rules for directives

Revision ID: 008
Revises: 007
Create Date: 2026-12-07
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, UUID

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_configs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("group_id", UUID(as_uuid=True), sa.ForeignKey("groups.id"), nullable=False, unique=True),
        sa.Column("token_encrypted", sa.LargeBinary, nullable=False),
        sa.Column("token_last4", sa.String(4), nullable=False),
        sa.Column("phone_number_id", sa.String(40), nullable=False),
        sa.Column("display_phone_number", sa.String(40)),
        sa.Column("verified_name", sa.String(120)),
        sa.Column("updated_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "routing_rules",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", UUID(as_uuid=True), sa.ForeignKey("restaurants.id"), nullable=False, index=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("target_roles", ARRAY(sa.String(10)), nullable=False, server_default="{}"),
        sa.Column("target_user_ids", ARRAY(UUID(as_uuid=True)), nullable=False, server_default="{}"),
        sa.Column("on_duty_only", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("restaurant_id", "name", name="uq_routing_rule_name"),
    )
    op.add_column("directives", sa.Column("rule_id", UUID(as_uuid=True),
                                          sa.ForeignKey("routing_rules.id", ondelete="SET NULL")))


def downgrade() -> None:
    op.drop_column("directives", "rule_id")
    op.drop_table("routing_rules")
    op.drop_table("whatsapp_configs")
