"""Enterprise chains vs independent venues: group kind, chain owner, pending outlets, chain versions, settlement

Revision ID: 010
Revises: 009
Create Date: 2026-12-08
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("groups", sa.Column("kind", sa.String(12), nullable=False, server_default="chain"))
    op.add_column("groups", sa.Column("owner_user_id", UUID(as_uuid=True),
                                      sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("groups", sa.Column("version", sa.Integer, nullable=False, server_default="1"))
    op.add_column("groups", sa.Column("merged_into_id", UUID(as_uuid=True), sa.ForeignKey("groups.id")))
    for col, size in (("legal_name", 160), ("gstin", 15), ("billing_email", 254), ("settlement_upi", 100)):
        op.add_column("groups", sa.Column(col, sa.String(size)))
    op.create_check_constraint("ck_group_kind", "groups", "kind IN ('chain', 'independent')")
    # Existing data: a group holding exactly one restaurant with the group's own name was auto-created as a
    # "single-outlet group" -> independent venue. Everything else stays a chain.
    op.execute("""
        UPDATE groups g SET kind = 'independent'
        WHERE (SELECT count(*) FROM restaurants r WHERE r.group_id = g.id) = 1
          AND EXISTS (SELECT 1 FROM restaurants r WHERE r.group_id = g.id AND r.name = g.name)
    """)

    op.create_table(
        "pending_outlets",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("group_id", UUID(as_uuid=True), sa.ForeignKey("groups.id", ondelete="CASCADE"), nullable=False,
                  index=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("slug", sa.String(60), nullable=False),
        sa.Column("phone", sa.String(20)),
        sa.Column("address", sa.String(255)),
        sa.Column("note", sa.String(255)),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "chain_versions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("group_id", UUID(as_uuid=True), sa.ForeignKey("groups.id"), nullable=False, index=True),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("summary", sa.String(300), nullable=False),
        sa.Column("snapshot", JSONB, nullable=False),
        sa.Column("actor_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("group_id", "version", name="uq_chain_version"),
    )


def downgrade() -> None:
    op.drop_table("chain_versions")
    op.drop_table("pending_outlets")
    op.drop_constraint("ck_group_kind", "groups")
    for col in ("settlement_upi", "billing_email", "gstin", "legal_name", "merged_into_id", "version",
                "owner_user_id", "kind"):
        op.drop_column("groups", col)
