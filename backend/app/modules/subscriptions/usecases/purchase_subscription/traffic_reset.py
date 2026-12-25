"""Paid traffic reset (fork PurchaseType.TRAFFIC_RESET).

Resets the panel traffic counter without touching the term or the device ceiling.
"""

from loguru import logger
from remnapy import RemnawaveSDK

from app.core.actor import Actor
from app.core.db.uow import UnitOfWork
from app.core.enums import SubscriptionStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import ValidationError
from app.core.ports import EventPublisher
from app.modules.subscriptions.dto import PurchaseSubscriptionDto, SubscriptionDto
from app.modules.subscriptions.eligibility import get_owned_target
from app.modules.subscriptions.events import SubscriptionEditedEvent
from app.modules.subscriptions.lifecycle import SubscriptionLifecycleService
from app.modules.subscriptions.panel import sync_status_after_reset
from app.modules.subscriptions.repository import SubscriptionRepository
from app.modules.users import UserRepository


class TrafficResetPurchase:
    def __init__(
        self,
        subscription_repository: SubscriptionRepository,
        user_repository: UserRepository,
        remnawave_sdk: RemnawaveSDK,
        uow: UnitOfWork,
        event_publisher: EventPublisher,
        lifecycle_service: SubscriptionLifecycleService,
    ) -> None:
        self._subscription_repository = subscription_repository
        self._user_repository = user_repository
        self._remnawave_sdk = remnawave_sdk
        self._uow = uow
        self._event_publisher = event_publisher
        self._lifecycle_service = lifecycle_service

    async def run(self, actor: Actor, data: PurchaseSubscriptionDto) -> SubscriptionDto:
        async with self._uow:
            if data.target_subscription_id is None:
                raise ValidationError(
                    "target_subscription_id is required for a TRAFFIC_RESET purchase",
                    code=ErrorCode.TARGET_SUBSCRIPTION_REQUIRED,
                )
            target = await get_owned_target(
                self._subscription_repository, data.target_subscription_id, data.user_id
            )
            if target.status is SubscriptionStatus.DELETED:
                raise ValidationError(
                    "Cannot reset traffic of a deleted subscription",
                    code=ErrorCode.SUBSCRIPTION_DELETED,
                )
        panel_user = await self._remnawave_sdk.users.reset_user_traffic(
            target.remnawave_user_id
        )
        subscription = await sync_status_after_reset(
            self._lifecycle_service, self._uow, target, panel_user
        )
        async with self._uow:
            owner = await self._user_repository.find_by_id(subscription.user_id)
            if owner is not None:
                await self._event_publisher.publish(
                    SubscriptionEditedEvent(
                        actor=actor,
                        target=owner,
                        action="reset_traffic",
                        subscription_id=subscription.id,
                        payment_key=data.idempotency_key,
                    )
                )
        logger.info(f"{actor.log} Reset traffic of subscription '{subscription.id}' (paid)")
        return subscription
