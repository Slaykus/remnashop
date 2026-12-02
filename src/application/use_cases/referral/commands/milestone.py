from dataclasses import dataclass

from loguru import logger

from src.application.common import EventPublisher, Interactor
from src.application.common.dao import ReferralDao, UserDao
from src.application.common.uow import UnitOfWork
from src.application.dto import UserDto
from src.application.events import ReferralMilestoneEvent
from src.core.config import AppConfig
from src.core.config.referral_milestones import get_discount_for_tier, get_tier_for_count


@dataclass(frozen=True)
class CheckReferralMilestoneDto:
    referrer_telegram_id: int | None = None
    referrer_id: int | None = None

    def __post_init__(self) -> None:
        if self.referrer_telegram_id is None and self.referrer_id is None:
            raise ValueError("Either referrer_telegram_id or referrer_id must be provided")


class CheckReferralMilestone(Interactor[CheckReferralMilestoneDto, None]):
    required_permission = None

    def __init__(
        self,
        uow: UnitOfWork,
        user_dao: UserDao,
        referral_dao: ReferralDao,
        event_publisher: EventPublisher,
        config: AppConfig,
    ) -> None:
        self.uow = uow
        self.user_dao = user_dao
        self.referral_dao = referral_dao
        self.event_publisher = event_publisher
        self.config = config

    async def _execute(self, actor: UserDto, data: CheckReferralMilestoneDto) -> None:
        referrer = (
            await self.user_dao.get_by_id(data.referrer_id)
            if data.referrer_id is not None
            else await self.user_dao.get_by_telegram_id(data.referrer_telegram_id)
        )
        if not referrer or referrer.id is None:
            logger.warning(
                "CheckReferralMilestone: referrer '%s' not found",
                data.referrer_id if data.referrer_id is not None else data.referrer_telegram_id,
            )
            return

        if not self.config.referral_milestones.enabled:
            logger.info("Referral milestone counter sync is disabled; skipping")
            return

        old_count = referrer.paid_referrals_count
        new_count = await self.referral_dao.get_paid_direct_referral_count(referrer.id)

        new_tier = get_tier_for_count(new_count)
        previous_discount = referrer.personal_discount

        referrer.paid_referrals_count = new_count

        # Recalculate from unique paid direct referrals; never lower a manual discount.
        milestone_discount = get_discount_for_tier(new_tier)
        referrer.personal_discount = max(previous_discount, milestone_discount)
        discount_increased = referrer.personal_discount > previous_discount
        if discount_increased:
            logger.info(
                f"Referrer '{referrer.telegram_id}' reached tier {new_tier} "
                f"(count={new_count}), discount={referrer.personal_discount}%"
            )

        await self.user_dao.update(referrer)
        await self.uow.commit()

        if discount_increased and new_count > old_count:
            event = ReferralMilestoneEvent(
                user=referrer,
                tier=new_tier,
                paid_referrals_count=new_count,
                discount=milestone_discount,
            )
            try:
                await self.event_publisher.publish(event)
            except Exception:
                logger.exception(
                    f"Failed to publish ReferralMilestoneEvent for user '{referrer.telegram_id}'"
                )
            else:
                logger.info(
                    f"Published ReferralMilestoneEvent for user '{referrer.telegram_id}' "
                    f"tier={new_tier}"
                )
        else:
            logger.debug(
                f"Referrer '{referrer.telegram_id}' count={new_count}, "
                f"discount unchanged ({referrer.personal_discount}%), no milestone event"
            )
