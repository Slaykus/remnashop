from datetime import datetime
from typing import Optional

from sqlalchemy import ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseSql


class UserExtras(BaseSql):
    """Fork per-user counters (migration 1070): milestone paid-referral count and
    the one-shot purchase-discount expiry."""

    __tablename__ = "user_extras"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    paid_referrals_count: Mapped[int] = mapped_column(Integer, server_default="0")
    purchase_discount_expires_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)
