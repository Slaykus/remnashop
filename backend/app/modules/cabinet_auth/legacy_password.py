from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.models.user_password_legacy import UserPasswordLegacy


class LegacyPasswordRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_hash(self, user_id: int) -> Optional[str]:
        row = (
            await self.session.execute(
                select(UserPasswordLegacy.password_hash).where(
                    UserPasswordLegacy.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        return row

    async def set_hash(self, user_id: int, password_hash: str) -> None:
        from sqlalchemy import insert

        await self.session.execute(
            insert(UserPasswordLegacy)
            .values(user_id=user_id, password_hash=password_hash)
            .on_conflict_do_update(
                index_elements=[UserPasswordLegacy.user_id],
                set_={"password_hash": password_hash},
            )
        )
