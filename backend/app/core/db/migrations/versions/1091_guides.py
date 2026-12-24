"""guides: public help articles (markdown, per-locale)

Revision ID: 1091
Revises: 1090
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "1091"
down_revision = "1090"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "guides",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(80), nullable=False, unique=True),
        sa.Column("category", sa.String(40), nullable=False, server_default="general"),
        sa.Column("published", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )
    op.create_table(
        "guide_translations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("guide_id", sa.Integer(), sa.ForeignKey("guides.id", ondelete="CASCADE"), nullable=False),
        sa.Column("locale", sa.String(8), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("summary", sa.String(400), nullable=False, server_default=""),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.UniqueConstraint("guide_id", "locale", name="uq_guide_translations_guide_locale"),
    )
    op.create_index("ix_guide_translations_guide_id", "guide_translations", ["guide_id"])


def downgrade() -> None:
    op.drop_index("ix_guide_translations_guide_id", table_name="guide_translations")
    op.drop_table("guide_translations")
    op.drop_table("guides")