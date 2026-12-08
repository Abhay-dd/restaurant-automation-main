"""per-portion out of stock: dishes.sold_out_portions

Revision ID: 006
Revises: 005
Create Date: 2026-12-07
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("dishes", sa.Column("sold_out_portions", ARRAY(sa.String(8)), nullable=False,
                                      server_default="{}"))
    op.create_check_constraint("ck_dish_sold_out_portions", "dishes",
                               "sold_out_portions <@ ARRAY['quarter','half','full']::varchar[]")


def downgrade() -> None:
    op.drop_constraint("ck_dish_sold_out_portions", "dishes")
    op.drop_column("dishes", "sold_out_portions")
