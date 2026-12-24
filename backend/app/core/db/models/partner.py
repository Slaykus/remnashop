"""Partner program: per-partner terms, per-payment accruals, payout facts.

Mirrors the fork's partner tables (created by migration 1085). An accrual is
computed once at payment confirmation and never recomputed; a payout is a fact.
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseSql


class Partner(BaseSql):
    __tablename__ = "partners"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True
    )
    rate_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), server_default="35.00")
    hold_days: Mapped[int] = mapped_column(Integer, server_default="7")
    min_payout: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default="500.00")
    max_bonus_days: Mapped[int] = mapped_column(Integer, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")
    payout_details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payout_requested_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # the fork's real table allows NULL timestamps (rows predate the mixin)
    created_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class PartnerPayout(BaseSql):
    __tablename__ = "partner_payouts"

    id: Mapped[int] = mapped_column(primary_key=True)
    partner_id: Mapped[int] = mapped_column(
        ForeignKey("partners.id", ondelete="CASCADE"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class PartnerEarning(BaseSql):
    __tablename__ = "partner_earnings"
    __table_args__ = (
        UniqueConstraint("transaction_id", name="uq_partner_earnings_transaction"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    partner_id: Mapped[int] = mapped_column(
        ForeignKey("partners.id", ondelete="CASCADE"), index=True
    )
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"), index=True
    )
    referred_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    rate_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    payment_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    # pending / available / paid / canceled
    status: Mapped[str] = mapped_column(String(16), server_default="pending")
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    payout_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("partner_payouts.id", ondelete="SET NULL"), index=True, nullable=True
    )
