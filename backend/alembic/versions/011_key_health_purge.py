"""WhatsApp key health (re-check, pause, alert) and guarded tenant purge

Revision ID: 011
Revises: 010
Create Date: 2026-12-08
"""
import sqlalchemy as sa
from alembic import op

revision = "011"
down_revision = "010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # key health: "failing" pauses every WhatsApp send of the chain until a re-check passes or a new key is saved
    op.add_column("whatsapp_configs", sa.Column("health", sa.String(10), nullable=False, server_default="ok"))
    op.add_column("whatsapp_configs", sa.Column("checked_at", sa.DateTime(timezone=True)))
    op.add_column("whatsapp_configs", sa.Column("failing_since", sa.DateTime(timezone=True)))
    op.add_column("whatsapp_configs", sa.Column("failure_reason", sa.String(300)))
    op.add_column("whatsapp_configs", sa.Column("last_check_error", sa.String(300)))
    op.create_check_constraint("ck_whatsapp_health", "whatsapp_configs", "health IN ('ok', 'failing')")

    # purge needs a recent bill export first
    op.add_column("restaurants", sa.Column("last_export_at", sa.DateTime(timezone=True)))

    # the stock ledger stays append-only; the one exception is a super-admin purge of the whole tenant,
    # which sets app.purge = 'on' for its own transaction only (SET LOCAL). UPDATE is never allowed.
    op.execute("""
        CREATE OR REPLACE FUNCTION stock_movements_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND current_setting('app.purge', true) = 'on' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'stock_movements is append-only (% blocked)', TG_OP;
        END $$
    """)


def downgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION stock_movements_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'stock_movements is append-only (% blocked)', TG_OP;
        END $$
    """)
    op.drop_column("restaurants", "last_export_at")
    op.drop_constraint("ck_whatsapp_health", "whatsapp_configs")
    for col in ("last_check_error", "failure_reason", "failing_since", "checked_at", "health"):
        op.drop_column("whatsapp_configs", col)
