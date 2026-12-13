from datetime import datetime
from typing import Any, Optional

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseSql


class UserNotificationLog(BaseSql):
    """Fork reactivation dedup: one mail per customer per campaign step."""

    __tablename__ = "user_notification_log"
    __table_args__ = (UniqueConstraint("user_id", "kind", name="uq_user_notification_log"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(64))
    details: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    sent_at: Mapped[datetime] = mapped_column()
