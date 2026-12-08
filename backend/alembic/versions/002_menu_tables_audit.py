"""menu, tables, audit log, staff shifts, subscription + account tracking fields

Revision ID: 002
Revises: 001
Create Date: 2026-12-07
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def _timestamps():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def _restaurant_fk():
    return sa.Column("restaurant_id", UUID(as_uuid=True), sa.ForeignKey("restaurants.id"), nullable=False, index=True)


def upgrade() -> None:
    # --- step 1-2 gaps: subscription record, account tracking
    op.add_column("restaurants", sa.Column("subscription_plan", sa.String(40)))
    op.add_column("restaurants", sa.Column("paid_until", sa.Date))
    op.add_column("restaurants", sa.Column("subscription_note", sa.String(255)))
    op.add_column("restaurants", sa.Column("currency", sa.String(3), nullable=False, server_default="INR"))
    op.add_column("users", sa.Column("last_login_at", sa.DateTime(timezone=True)))
    op.add_column(
        "users", sa.Column("created_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"))
    )

    op.create_table(
        "audit_log",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("restaurant_id", UUID(as_uuid=True), sa.ForeignKey("restaurants.id"), index=True),
        sa.Column("group_id", UUID(as_uuid=True), sa.ForeignKey("groups.id"), index=True),
        sa.Column("actor_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("entity", sa.String(40), nullable=False),
        sa.Column("entity_id", UUID(as_uuid=True)),
        sa.Column("detail", JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), index=True),
    )
    op.create_table(
        "staff_shifts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        _restaurant_fk(),
        sa.Column(
            "user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("changed_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('online','offline')", name="ck_staff_shift_status"),
    )

    # --- step 3: menu and tables
    op.create_table(
        "categories",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        _restaurant_fk(),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
        sa.Column("archived", sa.Boolean, nullable=False, server_default=sa.false()),
        *_timestamps(),
        sa.UniqueConstraint("restaurant_id", "name", name="uq_category_restaurant_name"),
    )
    op.create_table(
        "dishes",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        _restaurant_fk(),
        sa.Column("category_id", UUID(as_uuid=True), sa.ForeignKey("categories.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(300)),
        sa.Column("price_paise", sa.Integer, nullable=False),
        sa.Column("veg", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("available", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("archived", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
        *_timestamps(),
        sa.UniqueConstraint("restaurant_id", "name", name="uq_dish_restaurant_name"),
        sa.CheckConstraint("price_paise > 0", name="ck_dish_price_positive"),
    )
    op.create_index("ix_dishes_restaurant_category", "dishes", ["restaurant_id", "category_id"])
    op.create_table(
        "dining_tables",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        _restaurant_fk(),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("label", sa.String(20), nullable=False),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("public_token", sa.String(32), nullable=False, unique=True),
        *_timestamps(),
        sa.UniqueConstraint("restaurant_id", "number", name="uq_table_restaurant_number"),
        sa.UniqueConstraint("restaurant_id", "label", name="uq_table_restaurant_label"),
        sa.CheckConstraint("number > 0", name="ck_table_number_positive"),
    )


def downgrade() -> None:
    for table in ("dining_tables", "dishes", "categories", "staff_shifts", "audit_log"):
        op.drop_table(table)
    op.drop_column("users", "created_by_id")
    op.drop_column("users", "last_login_at")
    for col in ("currency", "subscription_note", "paid_until", "subscription_plan"):
        op.drop_column("restaurants", col)
