from datetime import datetime
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.models.gift import Gift


class GiftRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, gift: Gift) -> Gift:
        self.session.add(gift)
        await self.session.flush()
        return gift

    async def get_by_token(self, token: str) -> Optional[Gift]:
        return (
            await self.session.execute(select(Gift).where(Gift.token == token))
        ).scalar_one_or_none()

    async def set_order(self, token: str, order_id: int) -> None:
        await self.session.execute(
            update(Gift).where(Gift.token == token).values(order_id=order_id)
        )

    async def mark_paid(self, order_id: int, code: str) -> None:
        await self.session.execute(
            update(Gift).where(Gift.order_id == order_id).values(paid=True, code=code)
        )

    async def mark_claimed(self, token: str, user_id: int) -> None:
        await self.session.execute(
            update(Gift).where(Gift.token == token).values(claimed=True, claimed_by=user_id)
        )


class GiftPaidMarkerAdapter:
    """Binds the gifts repository to the transactions-side GiftPaidMarker port."""

    def __init__(self, gift_repository: GiftRepository) -> None:
        self._gifts = gift_repository

    async def mark_paid(self, order_id: int, code: str) -> None:
        await self._gifts.mark_paid(order_id, code)
