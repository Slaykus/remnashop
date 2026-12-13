"""gift tokens (fork gift subscriptions)

Revision ID: 1073
Revises: 1072
Create Date: 2026-12-13

A gift is a paid order that issues a one-time subscription promocode; the token
links the buyer's payment to the code the recipient claims.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "1073"
down_revision: Union[str, None] = "1072"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "gifts",
        sa.Column("token", sa.String(64), primary_key=True),
        sa.Column("plan_id", sa.Integer(), nullable=False),
        sa.Column("duration_days", sa.Integer(), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column(
            "created_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("code", sa.String(64), nullable=True),
        sa.Column("paid", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("claimed", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "claimed_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("gifts")
