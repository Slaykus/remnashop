"""subscriptions: numeric panel user id (Remnawave 3.x)

Revision ID: 0062
Revises: 0061
Create Date: 2026-12-11

Панель 3.x больше не выдаёт юзерам полный UUID — только числовой id и
короткий short_uuid. Локальный user_remna_id остаётся стабильным ключом
подписки, а мостом к панели служит новая колонка user_remna_numeric_id.

Колонка nullable: у существующих подписок числового id пока нет, он
заполняется при синхронизации с панелью или резолвом по имени rs_<tg>.
Индекс нужен вебхукам: они приходят с числовым id и ищут подписку по нему.
"""

import sqlalchemy as sa
from alembic import op

revision = "0062"
down_revision = "0061"
branch_labels = None
depends_on = None


def _has_column(conn, table: str, column: str) -> bool:
    return bool(
        conn.execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
                "WHERE table_name=:t AND column_name=:c)"
            ),
            {"t": table, "c": column},
        ).scalar()
    )


def upgrade() -> None:
    conn = op.get_bind()
    if not _has_column(conn, "subscriptions", "user_remna_numeric_id"):
        op.add_column(
            "subscriptions",
            sa.Column("user_remna_numeric_id", sa.BigInteger(), nullable=True),
        )
    op.create_index(
        "ix_subscriptions_user_remna_numeric_id",
        "subscriptions",
        ["user_remna_numeric_id"],
        unique=False,
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index("ix_subscriptions_user_remna_numeric_id", table_name="subscriptions")
    conn = op.get_bind()
    if _has_column(conn, "subscriptions", "user_remna_numeric_id"):
        op.drop_column("subscriptions", "user_remna_numeric_id")
