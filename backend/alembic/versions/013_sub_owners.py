"""Hierarchical chain ownership: master owner (groups.owner_user_id) + regional / sub-owners scoped to outlets.

chain_sub_owners: one row per sub-owner of a chain (region label). outlet_scopes: at most one sub-owner per
outlet; composite foreign keys (group_id, ...) make the database refuse an outlet and a sub-owner from different
chains. pending_outlets.sub_owner_id: allocation made before an outlet opens.

Existing data: in every chain, an active owner of an outlet who is not the master owner becomes that outlet's
sub-owner (one per outlet: the earliest; any further non-master owner of the same outlet is deactivated, since an
outlet answers to one sub-owner).

Revision ID: 013
Revises: 012
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "013"
down_revision = "012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint("uq_restaurant_group_id", "restaurants", ["group_id", "id"])
    op.create_table(
        "chain_sub_owners",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("group_id", UUID(as_uuid=True), sa.ForeignKey("groups.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("username", sa.String(40), nullable=False),
        sa.Column("region", sa.String(80)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("group_id", "user_id", name="uq_sub_owner_group_user"),
        sa.UniqueConstraint("group_id", "id", name="uq_sub_owner_group_id"),
    )
    op.create_index("ix_chain_sub_owners_group_id", "chain_sub_owners", ["group_id"])
    op.create_index("ix_chain_sub_owners_user_id", "chain_sub_owners", ["user_id"])
    op.create_table(
        "outlet_scopes",
        sa.Column("restaurant_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("group_id", UUID(as_uuid=True), nullable=False),
        sa.Column("sub_owner_id", UUID(as_uuid=True), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["group_id", "restaurant_id"], ["restaurants.group_id", "restaurants.id"],
                                name="fk_scope_outlet_same_chain", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["group_id", "sub_owner_id"], ["chain_sub_owners.group_id", "chain_sub_owners.id"],
                                name="fk_scope_sub_owner_same_chain", ondelete="CASCADE"),
    )
    op.create_index("ix_outlet_scopes_group_id", "outlet_scopes", ["group_id"])
    op.create_index("ix_outlet_scopes_sub_owner_id", "outlet_scopes", ["sub_owner_id"])
    op.add_column("pending_outlets", sa.Column(
        "sub_owner_id", UUID(as_uuid=True), sa.ForeignKey("chain_sub_owners.id", ondelete="SET NULL")))

    # Existing non-master outlet owners of chains become sub-owners of those outlets.
    op.execute("""
        CREATE TEMP TABLE _extra ON COMMIT DROP AS
        SELECT DISTINCT ON (m.restaurant_id) m.restaurant_id, m.user_id, m.username, r.group_id
        FROM memberships m JOIN restaurants r ON r.id = m.restaurant_id JOIN groups g ON g.id = r.group_id
        WHERE g.kind = 'chain' AND g.owner_user_id IS NOT NULL AND m.role = 'owner' AND m.active
          AND m.user_id <> g.owner_user_id
        ORDER BY m.restaurant_id, m.created_at
    """)
    op.execute("""
        INSERT INTO chain_sub_owners (id, group_id, user_id, username)
        SELECT gen_random_uuid(), group_id, user_id, min(username) FROM _extra GROUP BY group_id, user_id
    """)
    op.execute("""
        INSERT INTO outlet_scopes (restaurant_id, group_id, sub_owner_id)
        SELECT e.restaurant_id, e.group_id, s.id FROM _extra e
        JOIN chain_sub_owners s ON s.group_id = e.group_id AND s.user_id = e.user_id
    """)
    op.execute("""
        UPDATE memberships m SET active = false
        FROM restaurants r, groups g
        WHERE r.id = m.restaurant_id AND g.id = r.group_id AND g.kind = 'chain' AND g.owner_user_id IS NOT NULL
          AND m.role = 'owner' AND m.active AND m.user_id <> g.owner_user_id
          AND NOT EXISTS (SELECT 1 FROM outlet_scopes o JOIN chain_sub_owners s ON s.id = o.sub_owner_id
                          WHERE o.restaurant_id = m.restaurant_id AND s.user_id = m.user_id)
    """)


def downgrade() -> None:
    op.drop_column("pending_outlets", "sub_owner_id")
    op.drop_table("outlet_scopes")
    op.drop_table("chain_sub_owners")
    op.drop_constraint("uq_restaurant_group_id", "restaurants", type_="unique")
