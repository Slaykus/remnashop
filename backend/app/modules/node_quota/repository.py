from datetime import datetime
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.models.user_node_quota import UserNodeQuota


class NodeQuotaRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_all(self) -> list[UserNodeQuota]:
        return list((await self.session.execute(select(UserNodeQuota))).scalars().all())

    async def get_by_user(self, user_id: int) -> Optional[UserNodeQuota]:
        return (
            await self.session.execute(
                select(UserNodeQuota).where(UserNodeQuota.user_id == user_id)
            )
        ).scalar_one_or_none()

    async def upsert(self, user_id: int, **values) -> None:
        stmt = pg_insert(UserNodeQuota).values(user_id=user_id, **values)
        await self.session.execute(
            stmt.on_conflict_do_update(index_elements=[UserNodeQuota.user_id], set_=values)
        )

    async def reset_monthly(
        self, period_start: datetime, keep_restricted_ids: list[int]
    ) -> int:
        result = await self.session.execute(
            update(UserNodeQuota)
            .where(UserNodeQuota.user_id.not_in(keep_restricted_ids))
            .values(
                period_start=period_start,
                used_bytes=0,
                reset_baseline_bytes=0,
                is_restricted=False,
                warned_at=None,
                restricted_at=None,
            )
        )
        return int(result.rowcount or 0)
