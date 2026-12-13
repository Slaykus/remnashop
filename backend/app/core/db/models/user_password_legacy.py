from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseSql


class UserPasswordLegacy(BaseSql):
    """Fork web-cabinet password hash, verbatim (migration 1071)."""

    __tablename__ = "user_password_legacy"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    password_hash: Mapped[str] = mapped_column(String(512))
