"""Owner of record: every group (chain or independent venue) links to its owner's user id.

Revision ID: 012
Revises: 011
"""
from alembic import op

revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Groups created before owners were recorded adopt their earliest active owner membership.
    op.execute("""
        UPDATE groups g SET owner_user_id = first.user_id
        FROM (SELECT DISTINCT ON (r.group_id) r.group_id, m.user_id
              FROM memberships m JOIN restaurants r ON r.id = m.restaurant_id
              WHERE m.role = 'owner' AND m.active
              ORDER BY r.group_id, m.created_at) AS first
        WHERE g.id = first.group_id AND g.owner_user_id IS NULL
    """)
    op.create_index("ix_groups_owner_user_id", "groups", ["owner_user_id"])


def downgrade() -> None:
    op.drop_index("ix_groups_owner_user_id", table_name="groups")
