"""Fork port: recompute a referrer's milestone tier from unique paid direct referrals.

Never lowers a manual personal discount; stores the count in user_extras and
publishes a milestone event only when the discount actually rose.
"""

from typing import Optional

from loguru import logger

from app.core.actor import Actor
from app.core.db.uow import UnitOfWork
from app.core.ports import EventPublisher
from app.core.usecase import UseCase
from app.modules.referrals.events import ReferralMilestoneEvent
from app.modules.referrals.milestone_repository import MilestoneRepository
from app.modules.referrals.milestones import get_discount_for_tier, get_tier_for_count
from app.modules.users import UserRepository


class CheckReferralMilestoneUseCase(UseCase[int, None]):
    required_permission = None

    def __init__(
        self,
        milestone_repository: MilestoneRepository,
        user_repository: UserRepository,
        event_publisher: EventPublisher,
        uow: UnitOfWork,
    ) -> None:
        self._milestone_repository = milestone_repository
        self._user_repository = user_repository
        self._event_publisher = event_publisher
        self._uow = uow

    async def _execute(self, actor: Actor, data: int) -> None:
        async with self._uow:
            # data is the paying invitee; the milestone accrues to their direct referrer
            referrer_id = await self._milestone_repository.find_direct_referrer(data)
            if referrer_id is None:
                return
            user = await self._user_repository.find_by_id(referrer_id)
            if user is None:
                return
            previous_discount, old_count = await self._milestone_repository.get_state(referrer_id)
            new_count = await self._milestone_repository.get_paid_direct_count(referrer_id)
            tier = get_tier_for_count(new_count)
            milestone_discount = get_discount_for_tier(tier)
            new_discount = max(previous_discount, milestone_discount)
            await self._milestone_repository.apply(referrer_id, new_count, new_discount)
        increased = new_discount > previous_discount
        if increased and new_count > old_count:
            await self._event_publisher.publish(
                ReferralMilestoneEvent(
                    user=user, tier=tier, paid_referrals_count=new_count, discount=milestone_discount
                )
            )
            logger.info(
                f"Referrer '{referrer_id}' reached tier {tier} (count={new_count}), "
                f"discount={new_discount}%"
            )
