"""editable cabinet tagline (login hero slogan)

Revision ID: 1090
Revises: 1089
Create Date: 2026-12-14
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "1090"
down_revision: Union[str, None] = "1089"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("appearance_settings", sa.Column("tagline", sa.String(120), nullable=True))


def downgrade() -> None:
    op.drop_column("appearance_settings", "tagline")