"""Review requests, tiered loyalty, CRM data hygiene

Revision ID: 009
Revises: 008
Create Date: 2026-12-07
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None

OLD_KIND = (
    "(kind = 'bill' AND bill_id IS NOT NULL AND campaign_id IS NULL AND directive_id IS NULL)"
    " OR (kind = 'campaign' AND campaign_id IS NOT NULL AND bill_id IS NULL AND directive_id IS NULL)"
    " OR (kind = 'directive' AND directive_id IS NOT NULL AND recipient_user_id IS NOT NULL"
    " AND bill_id IS NULL AND campaign_id IS NULL)"
)
# review / loyalty messages go to a customer and carry no bill, campaign or staff data
NEW_KIND = OLD_KIND + (
    " OR (kind IN ('review', 'loyalty') AND bill_id IS NULL AND campaign_id IS NULL AND directive_id IS NULL"
    " AND recipient_user_id IS NULL)"
)


def upgrade() -> None:
    op.create_table(
        "crm_settings",
        sa.Column("restaurant_id", UUID(as_uuid=True), sa.ForeignKey("restaurants.id"), primary_key=True),
        # Module 3: review requests
        sa.Column("review_url", sa.String(500)),
        sa.Column("review_enabled", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("review_message", sa.String(500)),
        sa.Column("review_every_days", sa.Integer, nullable=False, server_default="30"),
        # Module 4: loyalty tiers
        sa.Column("loyalty_enabled", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("loyalty_window_days", sa.Integer, nullable=False, server_default="90"),
        sa.Column("elite_label", sa.String(30), nullable=False, server_default="Gold"),
        sa.Column("elite_min_visits", sa.Integer, nullable=False, server_default="4"),
        sa.Column("regular_label", sa.String(30), nullable=False, server_default="Silver"),
        sa.Column("regular_min_visits", sa.Integer, nullable=False, server_default="2"),
        sa.Column("elite_advance_message", sa.String(500)),
        sa.Column("elite_maintain_message", sa.String(500)),
        sa.Column("regular_advance_message", sa.String(500)),
        sa.Column("regular_maintain_message", sa.String(500)),
        sa.Column("maintain_every_days", sa.Integer, nullable=False, server_default="30"),
        # Module 5: data hygiene
        sa.Column("hygiene_window_months", sa.Integer, nullable=False, server_default="3"),
        sa.Column("hygiene_max_visits", sa.Integer, nullable=False, server_default="1"),
        sa.Column("hygiene_sweep_days", sa.Integer, nullable=False, server_default="7"),
        sa.Column("hygiene_last_sweep_at", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("review_every_days BETWEEN 1 AND 365", name="ck_crm_review_every"),
        sa.CheckConstraint("loyalty_window_days BETWEEN 30 AND 365", name="ck_crm_loyalty_window"),
        sa.CheckConstraint("regular_min_visits >= 2 AND elite_min_visits > regular_min_visits",
                           name="ck_crm_tier_visits"),
        sa.CheckConstraint("maintain_every_days BETWEEN 7 AND 365", name="ck_crm_maintain_every"),
        sa.CheckConstraint("hygiene_window_months BETWEEN 3 AND 5", name="ck_crm_hygiene_window"),
        sa.CheckConstraint("hygiene_max_visits BETWEEN 1 AND 3", name="ck_crm_hygiene_visits"),
        sa.CheckConstraint("hygiene_sweep_days IN (1, 7, 30)", name="ck_crm_hygiene_sweep"),
    )
    op.add_column("customers", sa.Column("loyalty_tier", sa.String(10), nullable=False, server_default="member"))
    op.add_column("customers", sa.Column("tier_changed_at", sa.DateTime(timezone=True)))
    op.add_column("customers", sa.Column("loyalty_reward_at", sa.DateTime(timezone=True)))
    op.add_column("customers", sa.Column("review_requested_at", sa.DateTime(timezone=True)))
    op.add_column("customers", sa.Column("flagged_at", sa.DateTime(timezone=True)))
    op.create_check_constraint("ck_customer_tier", "customers", "loyalty_tier IN ('member', 'regular', 'elite')")
    op.create_index("ix_customers_flagged", "customers", ["restaurant_id", "flagged_at"])
    op.drop_constraint("ck_wa_kind_payload", "whatsapp_messages")
    op.create_check_constraint("ck_wa_kind_payload", "whatsapp_messages", NEW_KIND)
    op.create_index("ix_wa_customer", "whatsapp_messages", ["customer_id"])


def downgrade() -> None:
    op.drop_index("ix_wa_customer", "whatsapp_messages")
    op.execute("DELETE FROM whatsapp_messages WHERE kind IN ('review', 'loyalty')")
    op.drop_constraint("ck_wa_kind_payload", "whatsapp_messages")
    op.create_check_constraint("ck_wa_kind_payload", "whatsapp_messages", OLD_KIND)
    op.drop_index("ix_customers_flagged", "customers")
    op.drop_constraint("ck_customer_tier", "customers")
    for col in ("flagged_at", "review_requested_at", "loyalty_reward_at", "tier_changed_at", "loyalty_tier"):
        op.drop_column("customers", col)
    op.drop_table("crm_settings")
