"""user_node_quota: created_at/updated_at defaults (upsert inserts omit them)

Revision ID: 1092
Revises: 1091
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "1092"
down_revision = "1091"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("user_node_quota", "created_at", server_default=sa.text("now()"))
    op.alter_column("user_node_quota", "updated_at", server_default=sa.text("now()"))


def downgrade() -> None:
    op.alter_column("user_node_quota", "created_at", server_default=None)
    op.alter_column("user_node_quota", "updated_at", server_default=None)