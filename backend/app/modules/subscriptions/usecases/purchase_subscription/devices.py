"""Paid device add-on (fork PurchaseType.DEVICES).

The order's plan_snapshot.device_limit carries the new TOTAL ceiling the customer
paid for. The bought add-on is the difference over the plan base and any existing
DEVICES entitlements (gifts stay gifts); it is stored as an entitlement so it
survives renewals. Term and traffic are untouched.
"""

from loguru import logger
from remnapy import RemnawaveSDK
from remnapy.models import UpdateUserRequestDto

from app.core.actor import Actor
from app.core.db.uow import UnitOfWork
from app.core.enums import AddOnType, SubscriptionStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import ValidationError
from app.core.ports import EventPublisher
from app.modules.subscriptions.dto import PurchaseSubscriptionDto, SubscriptionDto
from app.modules.subscriptions.eligibility import get_owned_target
from app.modules.subscriptions.events import SubscriptionAddOnGrantedEvent
from app.modules.subscriptions.repository import SubscriptionRepository
from app.modules.users import UserRepository


class DevicesPurchase:
    def __init__(
        self,
        subscription_repository: SubscriptionRepository,
        user_repository: UserRepository,
        remnawave_sdk: RemnawaveSDK,
        uow: UnitOfWork,
        event_publisher: EventPublisher,
    ) -> None:
        self._subscription_repository = subscription_repository
        self._user_repository = user_repository
        self._remnawave_sdk = remnawave_sdk
        self._uow = uow
        self._event_publisher = event_publisher

    async def run(self, actor: Actor, data: PurchaseSubscriptionDto) -> SubscriptionDto:
        async with self._uow:
            if data.target_subscription_id is None:
                raise ValidationError(
                    "target_subscription_id is required for a DEVICES purchase",
                    code=ErrorCode.TARGET_SUBSCRIPTION_REQUIRED,
                )
            target = await get_owned_target(
                self._subscription_repository, data.target_subscription_id, data.user_id
            )
            if target.status is SubscriptionStatus.DELETED:
                raise ValidationError(
                    "Cannot add devices to a deleted subscription",
                    code=ErrorCode.SUBSCRIPTION_DELETED,
                )
            base = target.device_limit
            existing = sum(
                e.amount for e in target.addon_entitlements if e.type is AddOnType.DEVICES
            )
            new_total = data.plan_snapshot.device_limit
            bought = max(0, new_total - base - existing)
            if bought > 0:
                subscription = await self._subscription_repository.grant_entitlement(
                    subscription_id=target.id,
                    addon_id=None,
                    addon_type=AddOnType.DEVICES,
                    amount=bought,
                    idempotency_key=data.idempotency_key,
                )
            else:
                subscription = await self._subscription_repository.get_by_id(target.id)
            # devices are the row's even in grace; push the raised ceiling
            await self._remnawave_sdk.users.update_user(
                UpdateUserRequestDto(
                    id=subscription.remnawave_user_id,
                    hwid_device_limit=subscription.effective_device_limit,
                )
            )
            owner = await self._user_repository.find_by_id(subscription.user_id)
            if owner is not None and bought > 0:
                await self._event_publisher.publish(
                    SubscriptionAddOnGrantedEvent(
                        actor=actor,
                        target=owner,
                        subscription_id=subscription.id,
                        addon_id=None,
                        addon_type=AddOnType.DEVICES,
                        amount=bought,
                        payment_key=data.idempotency_key,
                    )
                )
        logger.info(
            f"{actor.log} Devices raised to '{subscription.effective_device_limit}' "
            f"(+{bought}) for subscription '{subscription.id}'"
        )
        return subscription
