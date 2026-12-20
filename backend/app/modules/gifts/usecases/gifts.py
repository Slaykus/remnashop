"""Gift subscriptions: paid order issues a one-time promocode the recipient claims."""

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from loguru import logger

from app.core.actor import Actor
from app.core.db.models.gift import Gift
from app.core.db.uow import UnitOfWork
from app.core.enums import Currency, PurchaseChannel, PurchaseType
from app.core.error_codes import ErrorCode
from app.core.exceptions import NotFoundError, PermissionDeniedError, ValidationError
from app.core.security.permissions import Permission
from app.core.usecase import UseCase
from app.core.utils.time import datetime_now
from app.modules.gifts.repository import GiftRepository
from app.modules.plans import PlanRepository
from app.modules.promocodes import ActivatePromocodeUseCase
from app.modules.promocodes.dto import ActivatePromocodeDto
from app.modules.transactions import CreateCheckoutUseCase
from app.modules.transactions.dto import CreateCheckoutDto

_GIFT_TTL_DAYS = 30


@dataclass(frozen=True, kw_only=True)
class CreateGiftDto:
    plan_id: int
    duration_days: int
    gateway_type: str
    message: Optional[str] = None


@dataclass(frozen=True, kw_only=True)
class GiftCreatedDto:
    token: str
    payment_url: Optional[str]


@dataclass(frozen=True, kw_only=True)
class GiftInfoDto:
    token: str
    plan_label: str
    plan_days: int
    message: Optional[str]
    created_by_username: str
    expires_at: str
    paid: bool
    claimed: bool


@dataclass(frozen=True, kw_only=True)
class GiftClaimedDto:
    plan_label: str
    message: Optional[str]


class CreateGiftUseCase(UseCase[CreateGiftDto, GiftCreatedDto]):
    required_permission = Permission.PUBLIC

    def __init__(
        self,
        gift_repository: GiftRepository,
        create_checkout: CreateCheckoutUseCase,
        uow: UnitOfWork,
    ) -> None:
        self._gifts = gift_repository
        self._checkout = create_checkout
        self._uow = uow

    async def _execute(self, actor: Actor, data: CreateGiftDto) -> GiftCreatedDto:
        token = uuid.uuid4().hex
        async with self._uow:
            await self._gifts.create(
                Gift(
                    token=token,
                    plan_id=data.plan_id,
                    duration_days=data.duration_days,
                    message=data.message,
                    created_by=actor.id,
                    expires_at=datetime_now() + timedelta(days=_GIFT_TTL_DAYS),
                    created_at=datetime_now(),
                )
            )
        result = await self._checkout(
            actor,
            CreateCheckoutDto(
                plan_id=data.plan_id,
                duration_days=data.duration_days,
                currency=Currency.RUB,
                purchase_type=PurchaseType.NEW,
                channel=PurchaseChannel.CABINET,
                gateway_type=data.gateway_type,
                in_telegram=False,
                is_gift=True,
            ),
        )
        async with self._uow:
            await self._gifts.set_order(token, result.order_id)
        return GiftCreatedDto(token=token, payment_url=result.confirmation_url)


class GetGiftUseCase(UseCase[str, GiftInfoDto]):
    required_permission = Permission.PUBLIC

    def __init__(
        self,
        gift_repository: GiftRepository,
        plan_repository: PlanRepository,
        uow: UnitOfWork,
    ) -> None:
        self._gifts = gift_repository
        self._plans = plan_repository
        self._uow = uow

    async def _execute(self, actor: Actor, data: str) -> GiftInfoDto:
        async with self._uow:
            gift = await self._gifts.get_by_token(data)
            if gift is None:
                raise NotFoundError("Gift not found", code=ErrorCode.GIFT_NOT_FOUND)
            plan = await self._plans.get_by_id(gift.plan_id)
            creator = gift.created_by
        return GiftInfoDto(
            token=gift.token,
            plan_label=f"{plan.name} · {gift.duration_days}d",
            plan_days=gift.duration_days,
            message=gift.message,
            created_by_username=str(creator),
            expires_at=gift.expires_at.isoformat(),
            paid=gift.paid,
            claimed=gift.claimed,
        )


class GetGiftCodeUseCase(UseCase[str, str]):
    required_permission = Permission.PUBLIC

    def __init__(self, gift_repository: GiftRepository, uow: UnitOfWork) -> None:
        self._gifts = gift_repository
        self._uow = uow

    async def _execute(self, actor: Actor, data: str) -> str:
        async with self._uow:
            gift = await self._gifts.get_by_token(data)
            if gift is None:
                raise NotFoundError("Gift not found", code=ErrorCode.GIFT_NOT_FOUND)
            if gift.created_by != actor.id:
                raise PermissionDeniedError("Only the buyer sees the code")
            if not gift.paid or gift.code is None:
                raise ValidationError("Gift not paid yet", code=ErrorCode.GIFT_NOT_PAID)
            return gift.code


class ClaimGiftUseCase(UseCase[str, GiftClaimedDto]):
    required_permission = Permission.PUBLIC

    def __init__(
        self,
        gift_repository: GiftRepository,
        plan_repository: PlanRepository,
        activate_promocode: ActivatePromocodeUseCase,
        uow: UnitOfWork,
    ) -> None:
        self._gifts = gift_repository
        self._plans = plan_repository
        self._activate = activate_promocode
        self._uow = uow

    async def _execute(self, actor: Actor, data: str) -> GiftClaimedDto:
        async with self._uow:
            gift = await self._gifts.get_by_token(data)
            if gift is None:
                raise NotFoundError("Gift not found", code=ErrorCode.GIFT_NOT_FOUND)
            if not gift.paid or gift.code is None:
                raise ValidationError("Gift not paid yet", code=ErrorCode.GIFT_NOT_PAID)
            if gift.claimed:
                raise ValidationError("Gift already claimed", code=ErrorCode.GIFT_CLAIMED)
            if gift.expires_at < datetime_now():
                raise ValidationError("Gift expired", code=ErrorCode.GIFT_EXPIRED)
            plan = await self._plans.get_by_id(gift.plan_id)
        await self._activate(actor, ActivatePromocodeDto(code=gift.code))
        async with self._uow:
            await self._gifts.mark_claimed(data, actor.id)
        logger.info(f"{actor.log} claimed gift {data}")
        return GiftClaimedDto(plan_label=f"{plan.name} · {gift.duration_days}d", message=gift.message)
