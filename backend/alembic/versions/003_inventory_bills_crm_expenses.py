"""inventory + recipes + append-only stock ledger, bills, CRM customers, expenses

Revision ID: 003
Revises: 002
Create Date: 2026-12-07
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def _ts():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def _id():
    return sa.Column("id", UUID(as_uuid=True), primary_key=True)


def _rid(index: bool = True):
    return sa.Column("restaurant_id", UUID(as_uuid=True), sa.ForeignKey("restaurants.id"), nullable=False,
                     index=index)


def _user_fk(name: str):
    return sa.Column(name, UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"))


def upgrade() -> None:
    op.create_table(
        "ingredients", _id(), _rid(),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("base_unit", sa.String(2), nullable=False),
        sa.Column("stock_cached", sa.Integer, nullable=False, server_default="0"),
        sa.Column("reorder_level", sa.Integer, nullable=False, server_default="0"),
        sa.Column("cost_per_unit_paise", sa.Numeric(14, 4)),
        sa.Column("archived", sa.Boolean, nullable=False, server_default=sa.false()),
        *_ts(),
        sa.UniqueConstraint("restaurant_id", "name", name="uq_ingredient_restaurant_name"),
        sa.CheckConstraint("base_unit IN ('g','ml','pc')", name="ck_ingredient_unit"),
        sa.CheckConstraint("reorder_level >= 0", name="ck_ingredient_reorder"),
        sa.CheckConstraint("cost_per_unit_paise IS NULL OR cost_per_unit_paise >= 0", name="ck_ingredient_cost"),
    )
    op.create_table(
        "recipe_lines", _id(), _rid(),
        sa.Column("dish_id", UUID(as_uuid=True), sa.ForeignKey("dishes.id", ondelete="CASCADE"), nullable=False,
                  index=True),
        sa.Column("ingredient_id", UUID(as_uuid=True), sa.ForeignKey("ingredients.id"), nullable=False),
        sa.Column("quantity", sa.Integer, nullable=False),
        sa.UniqueConstraint("dish_id", "ingredient_id", name="uq_recipe_dish_ingredient"),
        sa.CheckConstraint("quantity > 0", name="ck_recipe_quantity"),
    )
    op.create_table(
        "bill_counters",
        sa.Column("restaurant_id", UUID(as_uuid=True), sa.ForeignKey("restaurants.id"), primary_key=True),
        sa.Column("financial_year", sa.String(7), primary_key=True),
        sa.Column("last_number", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_table(
        "customers", _id(), _rid(),
        sa.Column("phone", sa.String(10), nullable=False),
        sa.Column("name", sa.String(120)),
        sa.Column("first_visit", sa.DateTime(timezone=True)),
        sa.Column("last_visit", sa.DateTime(timezone=True)),
        sa.Column("visit_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("total_spend_paise", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("whatsapp_opt_in", sa.Boolean, nullable=False, server_default=sa.false()),
        *_ts(),
        sa.UniqueConstraint("restaurant_id", "phone", name="uq_customer_restaurant_phone"),
    )
    op.create_table(
        "bills", _id(), _rid(index=False),
        sa.Column("financial_year", sa.String(7), nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("table_id", UUID(as_uuid=True), sa.ForeignKey("dining_tables.id")),
        sa.Column("subtotal_paise", sa.Integer, nullable=False),
        sa.Column("discount_paise", sa.Integer, nullable=False, server_default="0"),
        sa.Column("tax_paise", sa.Integer),
        sa.Column("gstin", sa.String(15)),
        sa.Column("total_paise", sa.Integer, nullable=False),
        sa.Column("payment_mode", sa.String(10), nullable=False),
        sa.Column("customer_phone", sa.String(10)),
        sa.Column("customer_name", sa.String(120)),
        sa.Column("customer_id", UUID(as_uuid=True), sa.ForeignKey("customers.id", ondelete="SET NULL")),
        sa.Column("crm_applied", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("voided", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("void_reason", sa.String(200)),
        sa.Column("voided_at", sa.DateTime(timezone=True)),
        _user_fk("voided_by"),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        _user_fk("created_by"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("restaurant_id", "financial_year", "number", name="uq_bill_number"),
        sa.UniqueConstraint("restaurant_id", "idempotency_key", name="uq_bill_idempotency"),
        sa.CheckConstraint("payment_mode IN ('cash','upi','card')", name="ck_bill_payment_mode"),
        sa.CheckConstraint("discount_paise >= 0 AND discount_paise <= subtotal_paise", name="ck_bill_discount"),
        sa.CheckConstraint("total_paise >= 0", name="ck_bill_total"),
    )
    op.create_index("ix_bills_restaurant_created", "bills", ["restaurant_id", "created_at"])
    op.create_table(
        "bill_lines", _id(), _rid(index=False),
        sa.Column("bill_id", UUID(as_uuid=True), sa.ForeignKey("bills.id", ondelete="CASCADE"), nullable=False,
                  index=True),
        sa.Column("dish_id", UUID(as_uuid=True), sa.ForeignKey("dishes.id", ondelete="SET NULL")),
        sa.Column("position", sa.Integer, nullable=False, server_default="0"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("unit_price_paise", sa.Integer, nullable=False),
        sa.Column("quantity", sa.Integer, nullable=False),
        sa.Column("line_total_paise", sa.Integer, nullable=False),
        sa.Column("note", sa.String(200)),
        sa.CheckConstraint("quantity > 0", name="ck_bill_line_quantity"),
    )
    op.create_table(
        "consent_events", _id(), _rid(),
        sa.Column("customer_id", UUID(as_uuid=True), sa.ForeignKey("customers.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("type", sa.String(10), nullable=False),
        sa.Column("wording_shown", sa.String(300), nullable=False),
        _user_fk("recorded_by"),
        sa.Column("bill_id", UUID(as_uuid=True), sa.ForeignKey("bills.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("type IN ('granted','withdrawn')", name="ck_consent_type"),
    )
    op.create_table(
        "stock_movements", _id(), _rid(index=False),
        sa.Column("ingredient_id", UUID(as_uuid=True), sa.ForeignKey("ingredients.id"), nullable=False),
        sa.Column("change_qty", sa.Integer, nullable=False),
        sa.Column("reason", sa.String(10), nullable=False),
        sa.Column("unit_cost_paise", sa.Numeric(14, 4)),
        sa.Column("ref_bill_id", UUID(as_uuid=True), sa.ForeignKey("bills.id"), index=True),
        sa.Column("note", sa.String(200)),
        sa.Column("idempotency_key", sa.String(64)),
        _user_fk("created_by"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), index=True),
        sa.UniqueConstraint("restaurant_id", "idempotency_key", name="uq_stock_idempotency"),
        sa.CheckConstraint(
            "reason IN ('sale','purchase','waste','count','reversal','opening')", name="ck_stock_reason"
        ),
    )
    op.create_index("ix_stock_restaurant_ingredient", "stock_movements", ["restaurant_id", "ingredient_id"])
    # Hard rule 6: the stock ledger is append-only. Corrections are new rows (count, reversal).
    op.execute("""
        CREATE FUNCTION stock_movements_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'stock_movements is append-only (% blocked)', TG_OP;
        END $$;
    """)
    op.execute("""
        CREATE TRIGGER stock_movements_no_update_delete
        BEFORE UPDATE OR DELETE ON stock_movements
        FOR EACH ROW EXECUTE FUNCTION stock_movements_append_only();
    """)
    op.create_table(
        "expenses", _id(), _rid(index=False),
        sa.Column("category", sa.String(12), nullable=False),
        sa.Column("salary_role", sa.String(10)),
        sa.Column("amount_paise", sa.Integer, nullable=False),
        sa.Column("expense_date", sa.Date, nullable=False),
        sa.Column("period_month", sa.String(7), nullable=False),
        sa.Column("note", sa.String(200)),
        _user_fk("created_by"),
        *_ts(),
        sa.CheckConstraint("category IN ('salary','electricity','water','rent','other')", name="ck_expense_category"),
        sa.CheckConstraint(
            "(category = 'salary') = (salary_role IS NOT NULL)", name="ck_expense_salary_role"
        ),
        sa.CheckConstraint("amount_paise > 0", name="ck_expense_amount"),
    )
    op.create_index("ix_expenses_restaurant_date", "expenses", ["restaurant_id", "expense_date"])


def downgrade() -> None:
    op.drop_table("expenses")
    op.execute("DROP TRIGGER IF EXISTS stock_movements_no_update_delete ON stock_movements")
    op.execute("DROP FUNCTION IF EXISTS stock_movements_append_only()")
    for t in ("stock_movements", "consent_events", "bill_lines", "bills", "customers", "bill_counters",
              "recipe_lines", "ingredients"):
        op.drop_table(t)
