from typing import Optional

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.models.referral import Referral
from app.core.db.models.transaction import Transaction
from app.core.db.models.user import User
from app.core.db.models.user_extras import UserExtras
from app.core.enums import TransactionStatus


class MilestoneRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_paid_direct_count(self, referrer_id: int) -> int:
        """Unique direct (level-1) referrals who have at least one paid non-test order."""
        result = await self.session.execute(
            select(func.count(func.distinct(Referral.referred_id)))
            .join(Transaction, Transaction.user_id == Referral.referred_id)
            .where(
                Referral.referrer_id == referrer_id,
                Referral.level == 1,
                Transaction.status == TransactionStatus.PAID,
                Transaction.is_test.is_(False),
            )
        )
        return int(result.scalar_one() or 0)

    async def get_state(self, user_id: int) -> tuple[int, int]:
        """(personal_discount, paid_referrals_count)."""
        row = (
            await self.session.execute(
                select(User.personal_discount, UserExtras.paid_referrals_count)
                .outerjoin(UserExtras, UserExtras.user_id == User.id)
                .where(User.id == user_id)
            )
        ).one_or_none()
        if row is None:
            return 0, 0
        return int(row[0] or 0), int(row[1] or 0)

    async def apply(self, user_id: int, count: int, discount: int) -> None:
        await self.session.execute(
            insert(UserExtras)
            .values(user_id=user_id, paid_referrals_count=count)
            .on_conflict_do_update(
                index_elements=[UserExtras.user_id], set_={"paid_referrals_count": count}
            )
        )
        await self.session.execute(
            update(User).where(User.id == user_id).values(personal_discount=discount)
        )

    async def find_direct_referrer(self, referred_id: int) -> Optional[int]:
        result = await self.session.execute(
            select(Referral.referrer_id).where(
                Referral.referred_id == referred_id, Referral.level == 1
            )
        )
        return result.scalar_one_or_none()
