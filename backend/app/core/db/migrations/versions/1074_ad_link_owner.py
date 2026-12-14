"""partner-owned ad links

Revision ID: 1074
Revises: 1073
Create Date: 2026-12-14

A partner can own advertising links (self-service create/list in the cabinet); ownership is
independent of who created the row, so admin-created links can be handed to a partner.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "1074"
down_revision: Union[str, None] = "1073"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "ad_links",
        sa.Column(
            "owner_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_ad_links_owner_user_id", "ad_links", ["owner_user_id"])


def downgrade() -> None:
    op.drop_index("ix_ad_links_owner_user_id", table_name="ad_links")
    op.drop_column("ad_links", "owner_user_id")