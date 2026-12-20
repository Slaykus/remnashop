"""Checkout for a paid add-on: device pack (DEVICES) or traffic reset (TRAFFIC_RESET).

Priced from the AddOn catalog in the shop anchor currency. The order carries the
current plan snapshot; for DEVICES the snapshot's device_limit is the new total
ceiling (effective + addon amount) so DevicesPurchase grants exactly the pack.
"""

from dataclasses import replace
from datetime import timedelta
from typing import Final, Optional
from uuid import uuid4

from loguru import logger

from app.core.config import AppConfig
from app.core.db.uow import UnitOfWork
from app.core.enums import (
    AddOnType,
    DiscountSource,
    PaymentGatewayType,
    PaymentMethodKind,
    PurchaseChannel,
    PurchaseType,
    SubscriptionStatus,
    TransactionStatus,
)
from app.core.error_codes import ErrorCode
from app.core.exceptions import NotFoundError, PaymentGatewayError, ValidationError
from app.core.ports import EventPublisher
from app.core.security.permissions import Permission
from app.core.usecase import UseCase
from app.core.utils.time import datetime_now
from app.modules.gateways import GatewayRepository
from app.modules.plans import AddOnRepository
from app.modules.pricing import PricingRepository
from app.modules.subscriptions import SubscriptionRepository, get_owned_target
from app.modules.subscriptions.device_pricing import MAX_ADDON_DEVICES, one_more_device_price
from app.modules.transactions.dto import (
    AddonCheckoutDto,
    AddonCheckoutResultDto,
    CreateTransactionDto,
)
from app.modules.transactions.events import CheckoutCreatedEvent
from app.modules.transactions.gateways.factory import PaymentGatewayFactory
from app.modules.transactions.ports import PaymentTexts
from app.modules.transactions.repository import TransactionRepository
from app.modules.users import UserDto, UserRepository

_ORDER_TTL: Final[timedelta] = timedelta(minutes=30)


class AddonCheckoutUseCase(UseCase[AddonCheckoutDto, AddonCheckoutResultDto, UserDto]):
    required_permission = Permission.PUBLIC

    def __init__(
        self,
        subscription_repository: SubscriptionRepository,
        addon_repository: AddOnRepository,
        transaction_repository: TransactionRepository,
        gateway_repository: GatewayRepository,
        gateway_factory: PaymentGatewayFactory,
        payment_texts: PaymentTexts,
        user_repository: UserRepository,
        pricing_repository: PricingRepository,
        config: AppConfig,
        event_publisher: EventPublisher,
        uow: UnitOfWork,
    ) -> None:
        self._subscription_repository = subscription_repository
        self._addon_repository = addon_repository
        self._transaction_repository = transaction_repository
        self._gateway_repository = gateway_repository
        self._gateway_factory = gateway_factory
        self._payment_texts = payment_texts
        self._user_repository = user_repository
        self._pricing_repository = pricing_repository
        self._config = config
        self._event_publisher = event_publisher
        self._uow = uow

    async def _execute(self, actor: UserDto, data: AddonCheckoutDto) -> AddonCheckoutResultDto:
        async with self._uow:
            target = await get_owned_target(
                self._subscription_repository, data.target_subscription_id, actor.id
            )
            if target.status is SubscriptionStatus.DELETED:
                raise ValidationError(
                    "Cannot buy an add-on for a deleted subscription",
                    code=ErrorCode.SUBSCRIPTION_DELETED,
                )
            current_limit = target.effective_device_limit
            if current_limit <= 0:
                raise ValidationError(
                    "An unlimited subscription has no device ceiling to raise",
                    code=ErrorCode.SUBSCRIPTION_UNLIMITED,
                )
            new_total = current_limit + 1
            if new_total > MAX_ADDON_DEVICES:
                raise ValidationError(
                    "Device ceiling reached", code=ErrorCode.SUBSCRIPTION_LIMIT_REACHED
                )
            days_left = max(0, (target.expire_at - datetime_now()).days)
            if days_left <= 0:
                raise ValidationError(
                    "No paid days left to buy a device for",
                    code=ErrorCode.SUBSCRIPTION_EXPIRE_AT_IN_PAST,
                )
            anchor = (await self._pricing_repository.get_settings()).anchor_currency
            # marginal price of +1 device, prorated to days left at the term's rate
            price = one_more_device_price(
                current_devices=current_limit,
                term_days=target.plan_snapshot.duration_days,
                days=days_left,
            )
            if price <= 0:
                raise ValidationError(
                    "Nothing to pay for a device", code=ErrorCode.SUBSCRIPTION_EXPIRE_AT_IN_PAST
                )
            snapshot = replace(
                target.plan_snapshot,
                device_limit=new_total,
                price_paid=price,
                currency=anchor,
                duration_days=days_left,
            )
            purchase_type = PurchaseType.DEVICES
            gateway = await self._gateway_repository.get_by_type(data.gateway_type)
            if not gateway.is_active:
                raise ValidationError(
                    "Gateway is disabled", code=ErrorCode.GATEWAY_NOT_AVAILABLE
                )
            settings = await self._gateway_repository.get_raw_settings(data.gateway_type)
            order = await self._transaction_repository.create(
                CreateTransactionDto(
                    user_id=actor.id,
                    plan_id=snapshot.plan_id,
                    plan_snapshot=snapshot,
                    duration_days=0,
                    currency=anchor,
                    purchase_type=purchase_type,
                    channel=data.channel,
                    target_subscription_id=target.id,
                    gateway_type=data.gateway_type,
                    payment_method=data.payment_method,
                    base_price=price,
                    discount_percent=0,
                    discount_source=DiscountSource.NONE,
                    final_price=price,
                    anchor_base_price=price,
                    anchor_final_price=price,
                    customer_email=actor.email,
                    idempotency_key=uuid4().hex,
                    expires_at=datetime_now() + _ORDER_TTL,
                )
            )
            await self._event_publisher.publish(
                CheckoutCreatedEvent(
                    user=actor,
                    order_id=order.id,
                    gateway_type=order.gateway_type,
                    amount=str(order.final_price),
                    currency=order.currency,
                )
            )
        return_url = (
            f"{self._config.cabinet.url}/payment/result?order_id={order.id}"
            if self._config.cabinet.url
            else None
        )
        gateway_impl = self._gateway_factory.build(data.gateway_type, settings, return_url)
        try:
            text = await self._payment_texts.describe(order, actor.language)
            intent = await gateway_impl.create_payment(order, text)
        except Exception as error:
            async with self._uow:
                await self._transaction_repository.mark_status_if(
                    order.id,
                    TransactionStatus.FAILED,
                    current=frozenset({TransactionStatus.PENDING}),
                )
            logger.exception(f"Gateway '{data.gateway_type}' failed for addon order {order.id}")
            raise PaymentGatewayError(
                "The payment provider is unavailable", code=ErrorCode.PAYMENT_GATEWAY_ERROR
            ) from error
        async with self._uow:
            await self._transaction_repository.mark_status_if(
                order.id,
                TransactionStatus.PENDING,
                current=frozenset({TransactionStatus.PENDING}),
                external_payment_id=intent.provider_payment_id,
            )
        return AddonCheckoutResultDto(order_id=order.id, confirmation_url=intent.confirmation_url)
