from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field

from app.core.dto import ResponseModel


class PartnerResponse(ResponseModel):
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


class PartnerEarningResponse(ResponseModel):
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


class PartnerPayoutResponse(ResponseModel):
    id: int
    partner_id: int
    amount: Decimal
    note: Optional[str]
    created_at: datetime
    confirmed_at: Optional[datetime]
    created_by: Optional[int]


class PartnerBalanceResponse(ResponseModel):
    pending: Decimal
    available: Decimal
    paid: Decimal
    total: Decimal
    payments_count: int


class PartnerOverviewResponse(ResponseModel):
    partner: PartnerResponse
    balance: PartnerBalanceResponse
    earnings: list[PartnerEarningResponse]
    payouts: list[PartnerPayoutResponse]


class PartnerListResponse(ResponseModel):
    partners: list[PartnerResponse]


class CreatePartnerRequest(BaseModel):
    user_id: int
    rate_pct: Decimal = Field(default=Decimal("35.00"), ge=0, le=100)
    hold_days: int = Field(default=7, ge=0)
    min_payout: Decimal = Field(default=Decimal("500.00"), ge=0)
    max_bonus_days: int = Field(default=0, ge=0)
    payout_details: Optional[str] = None
    note: Optional[str] = None


class UpdatePartnerRequest(BaseModel):
    rate_pct: Optional[Decimal] = Field(default=None, ge=0, le=100)
    hold_days: Optional[int] = Field(default=None, ge=0)
    min_payout: Optional[Decimal] = Field(default=None, ge=0)
    max_bonus_days: Optional[int] = Field(default=None, ge=0)
    is_active: Optional[bool] = None
    payout_details: Optional[str] = None
    note: Optional[str] = None


class CreatePayoutRequest(BaseModel):
    amount: Decimal = Field(gt=0)
    note: Optional[str] = None
