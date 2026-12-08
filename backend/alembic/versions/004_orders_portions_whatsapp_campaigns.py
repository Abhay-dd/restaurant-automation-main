"""orders + order items, portion prices, bill public links, WhatsApp messages, campaigns, CRM threshold

Revision ID: 004
Revises: 003
Create Date: 2026-12-07
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def _id():
    return sa.Column("id", UUID(as_uuid=True), primary_key=True)


def _rid(index: bool = False):
    return sa.Column("restaurant_id", UUID(as_uuid=True), sa.ForeignKey("restaurants.id"), nullable=False,
                     index=index)


def _ts():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def upgrade() -> None:
    # Portions: Full = price_paise; Half / Quarter optional.
    op.add_column("dishes", sa.Column("price_half_paise", sa.Integer))
    op.add_column("dishes", sa.Column("price_quarter_paise", sa.Integer))
    op.create_check_constraint("ck_dish_portion_prices", "dishes",
                               "(price_half_paise IS NULL OR price_half_paise > 0)"
                               " AND (price_quarter_paise IS NULL OR price_quarter_paise > 0)")
    op.add_column("bill_lines", sa.Column("portion", sa.String(8), nullable=False, server_default="full"))
    op.add_column("restaurants", sa.Column("crm_frequent_min", sa.Integer, nullable=False, server_default="3"))

    # Public bill link (WhatsApp PDF). Backfill existing bills with a random token.
    op.add_column("bills", sa.Column("public_token", sa.String(32)))
    op.execute("UPDATE bills SET public_token = replace(gen_random_uuid()::text, '-', '') WHERE public_token IS NULL")
    op.alter_column("bills", "public_token", nullable=False)
    op.create_unique_constraint("uq_bill_public_token", "bills", ["public_token"])

    op.create_table(
        "orders", _id(), _rid(),
        sa.Column("table_id", UUID(as_uuid=True), sa.ForeignKey("dining_tables.id"), nullable=False),
        sa.Column("source", sa.String(6), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("order_note", sa.String(200)),
        sa.Column("waiter_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("public_token", sa.String(32), nullable=False, unique=True),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        sa.Column("bill_id", UUID(as_uuid=True), sa.ForeignKey("bills.id"), index=True),
        sa.Column("cancel_reason", sa.String(200)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("cooking_at", sa.DateTime(timezone=True)),
        sa.Column("ready_at", sa.DateTime(timezone=True), index=True),
        sa.Column("served_at", sa.DateTime(timezone=True)),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("restaurant_id", "idempotency_key", name="uq_order_idempotency"),
        sa.CheckConstraint("source IN ('guest','waiter')", name="ck_order_source"),
        sa.CheckConstraint("status IN ('pending','cooking','ready','served','paid','cancelled')",
                           name="ck_order_status"),
        sa.CheckConstraint("(status = 'paid') = (bill_id IS NOT NULL)", name="ck_order_paid_has_bill"),
    )
    op.create_index("ix_orders_restaurant_status", "orders", ["restaurant_id", "status"])
    op.create_index("ix_orders_restaurant_table", "orders", ["restaurant_id", "table_id"])
    op.create_table(
        "order_items", _id(), _rid(),
        sa.Column("order_id", UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False,
                  index=True),
        sa.Column("dish_id", UUID(as_uuid=True), sa.ForeignKey("dishes.id", ondelete="SET NULL")),
        sa.Column("position", sa.Integer, nullable=False, server_default="0"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("portion", sa.String(8), nullable=False, server_default="full"),
        sa.Column("unit_price_paise", sa.Integer, nullable=False),
        sa.Column("quantity", sa.Integer, nullable=False),
        sa.Column("note", sa.String(200)),
        sa.CheckConstraint("quantity > 0", name="ck_order_item_quantity"),
        sa.CheckConstraint("portion IN ('quarter','half','full')", name="ck_order_item_portion"),
    )

    op.create_table(
        "campaigns", _id(), _rid(index=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("cohort", sa.String(10), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("message", sa.String(1000), nullable=False),
        sa.Column("media_url", sa.String(500)),
        sa.Column("media_type", sa.String(8)),
        sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        *_ts(),
        sa.CheckConstraint("cohort IN ('one_time','repeat','frequent','lapsed','all')", name="ck_campaign_cohort"),
        sa.CheckConstraint("media_type IS NULL OR media_type IN ('image','document')", name="ck_campaign_media"),
    )
    op.create_table(
        "whatsapp_messages", _id(), _rid(),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("bill_id", UUID(as_uuid=True), sa.ForeignKey("bills.id"), index=True),
        sa.Column("campaign_id", UUID(as_uuid=True), sa.ForeignKey("campaigns.id", ondelete="CASCADE"), index=True),
        sa.Column("customer_id", UUID(as_uuid=True), sa.ForeignKey("customers.id", ondelete="SET NULL")),
        sa.Column("phone", sa.String(10), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="queued"),
        sa.Column("provider_message_id", sa.String(120)),
        sa.Column("error", sa.String(300)),
        *_ts(),
    )
    op.create_index("ix_wa_restaurant_phone_created", "whatsapp_messages", ["restaurant_id", "phone", "created_at"])


def downgrade() -> None:
    op.drop_table("whatsapp_messages")
    op.drop_table("campaigns")
    op.drop_table("order_items")
    op.drop_table("orders")
    op.drop_constraint("uq_bill_public_token", "bills")
    op.drop_column("bills", "public_token")
    op.drop_column("restaurants", "crm_frequent_min")
    op.drop_column("bill_lines", "portion")
    op.drop_constraint("ck_dish_portion_prices", "dishes")
    op.drop_column("dishes", "price_quarter_paise")
    op.drop_column("dishes", "price_half_paise")
