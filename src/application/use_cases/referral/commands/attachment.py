from dataclasses import dataclass
from typing import Optional

from loguru import logger

from src.application.common import EventPublisher, Interactor
from src.application.common.dao import ReferralDao, SettingsDao, UserDao
from src.application.common.uow import UnitOfWork
from src.application.dto import ReferralDto, UserDto
from src.application.events import ReferralAttachedEvent
from src.core.enums import ReferralLevel


@dataclass(frozen=True)
class AttachReferralDto:
    user_id: int
    referral_code: str


class AttachReferral(Interactor[AttachReferralDto, Optional[UserDto]]):
    required_permission = None

    def __init__(
        self,
        uow: UnitOfWork,
        settings_dao: SettingsDao,
        user_dao: UserDao,
        referral_dao: ReferralDao,
        event_publisher: EventPublisher,
    ) -> None:
        self.uow = uow
        self.settings_dao = settings_dao
        self.user_dao = user_dao
        self.referral_dao = referral_dao
        self.event_publisher = event_publisher

    async def _execute(self, actor: UserDto, data: AttachReferralDto) -> Optional[UserDto]:
        settings = await self.settings_dao.get()
        if not settings.referral.enable:
            logger.info("Referral skipped: referral system is disabled")
            return None

        referrer = await self.user_dao.get_by_referral_code(data.referral_code)

        if not referrer:
            logger.info(f"Referral skipped: referrer not found for code '{data.referral_code}'")
            return None

        if referrer.id == data.user_id:
            logger.warning(
                f"Referral skipped: self-referral by user '{data.user_id}' "
                f"with code '{data.referral_code}'"
            )
            return None

        if referrer.id is None:
            logger.warning(
                f"Referral skipped: referrer for code '{data.referral_code}' has no ID"
            )
            return None

        existing = await self.referral_dao.get_by_referred_id(data.user_id)
        if existing:
            logger.info(f"Referral skipped: user '{data.user_id}' already referred")
            return None

        referrer_parent = await self.referral_dao.get_by_referred_id(referrer.id)
        level = self._define_referral_level(bool(referrer_parent))

        logger.info(
            f"Referral detected '{referrer.remna_name}' -> "
            f"'{data.user_id}' with level '{level.name}'"
        )

        async with self.uow:
            referred = await self.user_dao.get_by_id(data.user_id)
            if not referred:
                logger.warning(f"Referral skipped: referred user not found '{data.user_id}'")
                return None

            await self.referral_dao.create_referral(
                ReferralDto(
                    level=level,
                    referrer=referrer,
                    referred=referred,
                )
            )
            await self.uow.commit()

        await self.event_publisher.publish(ReferralAttachedEvent(user=referrer, name=referred.name))

        return referrer

    def _define_referral_level(self, referrer_has_parent: bool) -> ReferralLevel:
        return ReferralLevel.SECOND if referrer_has_parent else ReferralLevel.FIRST
