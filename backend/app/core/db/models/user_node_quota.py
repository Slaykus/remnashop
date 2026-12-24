from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseSql


class UserNodeQuota(BaseSql):
    """Fork per-user monitored-node traffic quota (migration 1085), keyed by user_id."""

    __tablename__ = "user_node_quota"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True
    )
    is_restricted: Mapped[bool] = mapped_column(Boolean, server_default="false")
    period_start: Mapped[datetime] = mapped_column()
    used_bytes: Mapped[int] = mapped_column(BigInteger, server_default="0")
    reset_baseline_bytes: Mapped[int] = mapped_column(BigInteger, server_default="0")
    last_checked_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    warned_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    restricted_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)
