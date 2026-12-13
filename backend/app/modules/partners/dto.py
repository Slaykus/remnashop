from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional


@dataclass(frozen=True, kw_only=True)
class PartnerDto:
    id: int
    user_id: int
    rate_pct: Decimal
    hold_days: int
    min_payout: Decimal
    max_bonus_days: int
    is_active: bool
    payout_details: Optional[str]
    note: Optional[str]
    payout_requested_at: Optional[datetime]
    created_at: Optional[datetime]
    updated_at: Optional[datetime]


@dataclass(frozen=True, kw_only=True)
class PartnerEarningDto:
    id: int
    partner_id: int
    transaction_id: int
    referred_user_id: Optional[int]
    amount: Decimal
    rate_pct: Decimal
    payment_amount: Decimal
    status: str
    available_at: datetime
    created_at: datetime
    paid_at: Optional[datetime]
    payout_id: Optional[int]


@dataclass(frozen=True, kw_only=True)
class PartnerPayoutDto:
    id: int
    partner_id: int
    amount: Decimal
    note: Optional[str]
    created_at: datetime
    confirmed_at: Optional[datetime]
    created_by: Optional[int]


@dataclass(frozen=True, kw_only=True)
class PartnerBalanceDto:
    pending: Decimal
    available: Decimal
    paid: Decimal
    total: Decimal
    payments_count: int


@dataclass(frozen=True, kw_only=True)
class CreatePartnerDto:
    user_id: int
    rate_pct: Decimal = Decimal("35.00")
    hold_days: int = 7
    min_payout: Decimal = Decimal("500.00")
    max_bonus_days: int = 0
    payout_details: Optional[str] = None
    note: Optional[str] = None


@dataclass(frozen=True, kw_only=True)
class UpdatePartnerDto:
    partner_id: int
    rate_pct: Optional[Decimal] = None
    hold_days: Optional[int] = None
    min_payout: Optional[Decimal] = None
    max_bonus_days: Optional[int] = None
    is_active: Optional[bool] = None
    payout_details: Optional[str] = None
    note: Optional[str] = None


@dataclass(frozen=True, kw_only=True)
class RequestPayoutDto:
    partner_id: int


@dataclass(frozen=True, kw_only=True)
class CreatePayoutDto:
    partner_id: int
    amount: Decimal
    note: Optional[str] = None


@dataclass(frozen=True, kw_only=True)
class AccruePartnerEarningDto:
    user_id: int
    payment_key: str


@dataclass(frozen=True, kw_only=True)
class CancelPartnerEarningDto:
    payment_key: str


@dataclass(frozen=True, kw_only=True)
class PartnerOverviewDto:
    partner: PartnerDto
    balance: PartnerBalanceDto
    earnings: list[PartnerEarningDto]
    payouts: list[PartnerPayoutDto]


@dataclass(frozen=True, kw_only=True)
class GetPartnerOverviewDto:
    partner_id: int


@dataclass(frozen=True, kw_only=True)
class ListPartnersDto:
    pass
