"""fork extensions: purchase types, gift flag, fork sidecar tables

Revision ID: 1070
Revises: 1069
Create Date: 2026-12-13

Расширения под миграцию кастомного форка (0.8.2-based, цепочка 0001-0062):
- PurchaseType DEVICES/TRAFFIC_RESET (вариант Б: расширяем enum, значения
  исторических транзакций сохраняются как есть);
- transactions.is_gift (подарочные оплаты не должны плюсоваться плательщику
  в аналитике);
- sidecar-таблицы кастомных фич форка, которые ванильный конвертер не
  переносит: партнёрка, node_quota (ключ user_id вместо telegram_id),
  bonus/promo-поля рекламных ссылок, milestone-счётчик и срок скидки.
Таблицы называются как в форке (кроме user_node_quota/user_extras/
ad_link_extras) — порт фич подключит их без переименований.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "1070"
down_revision: Union[str, None] = "1069"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TYPE purchasetype ADD VALUE IF NOT EXISTS 'DEVICES'")
    op.execute("ALTER TYPE purchasetype ADD VALUE IF NOT EXISTS 'TRAFFIC_RESET'")

    op.add_column(
        "transactions",
        sa.Column("is_gift", sa.Boolean(), server_default="false", nullable=False),
    )

    op.create_table(
        "partners",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
            index=True,
        ),
        sa.Column("rate_pct", sa.Numeric(5, 2), server_default="35.00", nullable=False),
        sa.Column("hold_days", sa.Integer(), server_default="7", nullable=False),
        sa.Column("min_payout", sa.Numeric(12, 2), server_default="500.00", nullable=False),
        sa.Column("max_bonus_days", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("payout_details", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("payout_requested_at", sa.DateTime(timezone=True), nullable=True),
        # the fork's real table allows NULL timestamps (rows predate the mixin)
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "partner_payouts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "partner_id",
            sa.Integer(),
            sa.ForeignKey("partners.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )

    op.create_table(
        "partner_earnings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "partner_id",
            sa.Integer(),
            sa.ForeignKey("partners.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "transaction_id",
            sa.Integer(),
            sa.ForeignKey("transactions.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "referred_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("rate_pct", sa.Numeric(5, 2), nullable=False),
        sa.Column("payment_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("status", sa.String(16), server_default="pending", nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "payout_id",
            sa.Integer(),
            sa.ForeignKey("partner_payouts.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.UniqueConstraint("transaction_id", name="uq_partner_earnings_transaction"),
    )

    # ключ user_id вместо форкового telegram_id (псевдо-id веб-юзеров нормализованы)
    op.create_table(
        "user_node_quota",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
            index=True,
        ),
        sa.Column("is_restricted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_bytes", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column(
            "reset_baseline_bytes", sa.BigInteger(), server_default="0", nullable=False
        ),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("warned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("restricted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "ad_link_extras",
        sa.Column(
            "ad_link_id",
            sa.Integer(),
            sa.ForeignKey("ad_links.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("bonus_points", sa.Integer(), server_default="0", nullable=False),
        sa.Column("bonus_days", sa.Integer(), server_default="0", nullable=False),
        sa.Column("bonus_discount_pct", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "bonus_discount_once_pct", sa.Integer(), server_default="0", nullable=False
        ),
        sa.Column("clicks_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("promo_text", sa.Text(), nullable=True),
        sa.Column("promo_photo_id", sa.Text(), nullable=True),
        sa.Column("promo_media_type", sa.String(16), nullable=True),
        sa.Column("promo_format", sa.String(16), nullable=True),
        sa.Column(
            "promo_buttons",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column(
            "owner_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
    )

    op.create_table(
        "user_extras",
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("paid_referrals_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("purchase_discount_expires_at", sa.DateTime(timezone=True), nullable=True),
    )

    # click history before registration (fork ad_link_users); user_id mapped
    # from telegram_id where known, the raw id kept for unmapped clicks
    op.create_table(
        "ad_link_clicks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "ad_link_id",
            sa.Integer(),
            sa.ForeignKey("ad_links.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("user_telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("bonus_issued", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("ad_link_id", "user_telegram_id", name="uq_ad_link_clicks"),
    )


def downgrade() -> None:
    op.drop_table("ad_link_clicks")
    op.drop_table("user_extras")
    op.drop_table("ad_link_extras")
    op.drop_table("user_node_quota")
    op.drop_table("partner_earnings")
    op.drop_table("partner_payouts")
    op.drop_table("partners")
    op.drop_column("transactions", "is_gift")
    # Postgres can't drop an enum label; the fork values stay unused after a
    # downgrade (no rows carry them once the fork data is rolled back).
