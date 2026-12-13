"""fork cabinet password hashes (sidecar) for the ported password login

Revision ID: 1071
Revises: 1070
Create Date: 2026-12-13

The fork's web cabinet logged customers in with a password hashed as
scrypt(password + ":" + crypt_key), format scrypt$N$r$p$salt_b64url$digest_b64url.
Upstream's own password_hash column uses a different scheme (staff/dashboard),
so the client hashes are kept verbatim in a sidecar and verified by the ported
dual-format verifier. Rows are copied by the fork-mode legacy converter.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "1071"
down_revision: Union[str, None] = "1070"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_password_legacy",
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("password_hash", sa.String(512), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("user_password_legacy")
