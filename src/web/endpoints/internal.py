"""
Internal API for Rain VPN Web Personal Cabinet.

Endpoints protected by X-Internal-Key header (APP_WEB_API_KEY env var).
"""

from __future__ import annotations

import hashlib
from dataclasses import replace
import math
import os
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID
from typing import Annotated, Any

from loguru import logger

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Depends, Header, HTTPException, Response
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel
from remnapy import RemnawaveSDK

from src.application.common import BotService, EventPublisher, Remnawave
from decimal import Decimal

from src.application.common.dao import AdLinkDao, PartnerDao, PlanDao, PaymentGatewayDao, PromocodeDao, ReferralDao, SubscriptionDao, TransactionDao, UserDao, NodeQuotaDao
from src.core.config import AppConfig
from src.application.common.uow import UnitOfWork
from src.application.dto import ReferralDto, UserDto
from src.application.use_cases.partner.commands.manage import (
    CreatePartnerLink,
    CreatePartnerLinkDto,
    ConfirmPayout,
    ConfirmPayoutDto,
    RequestPayout,
    RequestPayoutDto,
    SetLinkBonus,
    SetLinkBonusDto,
    SavePayoutDetails,
    SavePayoutDetailsDto,
)
from src.application.services.pricing import PricingService
from src.application.services.device_pricing import devices_to_keep, recommended_plan_id
from src.application.use_cases.plan.queries.match import MatchPlan, MatchPlanDto
from src.application.dto.plan import PlanSnapshotDto
from src.application.dto.transaction import PriceDetailsDto
from src.application.use_cases.gateways.commands.payment import CreatePayment, CreatePaymentDto
from src.application.use_cases.remnawave.commands.management import DeleteUserDeviceDto, DeleteUserDevice, ReissueSubscription
from src.application.use_cases.user.queries.plans import GetAvailablePlans, GetAvailableTrial
from src.application.use_cases.subscription import AddSubscriptionDuration
from src.application.use_cases.subscription.commands.add_device import (
    CreateDeviceAddonPayment,
    CreateDeviceAddonPaymentDto,
    DeviceAddonError,
    GetDeviceAddonOffer,
    GetDeviceAddonOfferDto,
)
from src.application.use_cases.subscription.commands.management import AddSubscriptionDurationDto
from src.application.use_cases.subscription.commands.purchase import ActivateFreePlan, ActivateFreePlanDto
from src.application.use_cases.gateways.commands.payment import gift_code_for_payment
from src.application.use_cases.promocode.commands.activate import ActivatePromocode, ActivatePromocodeDto
from src.application.use_cases.user import SetUserPersonalDiscount
from src.application.use_cases.user.commands.profile_edit import SetUserPersonalDiscountDto
from src.core.exceptions import (
    AccountMergeConflictError,
    PromocodeAlreadyActivatedError,
    PromocodeError,
    PromocodeExpiredError,
    PromocodeNotAvailableError,
    PromocodeNotFoundError,
)
from src.core.enums import (
    Currency,
    PaymentGatewayType,
    PlanAvailability,
    PurchaseType,
    ReferralLevel,
    ReferralRewardType,
    SubscriptionStatus,
    TransactionStatus,
)
from src.core.utils.time import datetime_now
from src.application.services.account_merge import merged_expire_at, plan_source
from src.core.constants import AD_LINK_CODE_PATTERN, API_V1
from src.application.events import ErrorEvent

router = APIRouter(prefix=API_V1 + "/internal", tags=["internal"])

_ENV_KEY = "APP_WEB_API_KEY"


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------


async def verify_internal_key(x_internal_key: Annotated[str, Header()]) -> None:
    expected = os.environ.get(_ENV_KEY, "")
    if not expected:
        raise HTTPException(status_code=503, detail="Internal API is not configured (APP_WEB_API_KEY not set)")
    if not secrets.compare_digest(x_internal_key.encode(), expected.encode()):
        raise HTTPException(status_code=403, detail="Forbidden")


async def _report_payment_failure(
    error: Exception,
    *,
    what: str,
    user: UserDto,
    event_publisher: EventPublisher,
    config: AppConfig,
) -> None:
    """
    Записать провал создания платежа и сказать о нём владельцу.

    Раньше эти ошибки уходили в ответ 502 и больше никуда: кабинет показывал
    «не удалось», а у нас не оставалось ни строки. При этом платёж на стороне
    шлюза к тому моменту уже создан — он создаётся внутри той же транзакции
    БД, что и наша запись, — и если запись не сохранилась, у шлюза остаётся
    платёж, о котором мы не знаем. Узнали мы о таком только из его же
    вебхука об отмене час спустя.

    Уведомление идёт через ErrorEvent — тот же канал, которым о себе
    сообщают упавшие фоновые задачи. Своего сообщения не заводим: на платёжном
    пути важно, чтобы работало, а не чтобы красиво выглядело.
    """
    logger.exception(f"{user.log} {what} failed")

    try:
        await event_publisher.publish(ErrorEvent(**config.build.data, exception=error))
    except Exception as publish_error:
        # Не смогли сказать — но в логе уже записано, и это главное.
        logger.error(f"Failed to publish payment error event: {publish_error}")


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------


class UserResponse(BaseModel):
    id: int
    telegram_id: int
    username: str
    name: str
    points: int
    is_blocked: bool
    created_at: datetime
    personal_discount: int
    purchase_discount: int


class SubscriptionResponse(BaseModel):
    id: int
    status: str
    is_trial: bool
    expire_at: datetime | None
    days_left: int
    traffic_limit: int
    device_limit: int
    url: str | None
    plan_tag: str | None
    used_traffic_bytes: int = 0


class PlanPriceResponse(BaseModel):
    currency: str
    price: str


class PlanDurationResponse(BaseModel):
    id: int
    days: int
    prices: list[PlanPriceResponse]


class PlanResponse(BaseModel):
    id: int
    name: str
    type: str
    traffic_limit: int
    device_limit: int
    availability: str
    # Имя поля в ответе оставлено прежним ради совместимости с кабинетом;
    # в PlanDto оно с версии 0.8 называется allowed_telegram_ids.
    allowed_user_ids: list[int]
    durations: list[PlanDurationResponse]


class DeviceResponse(BaseModel):
    hwid: str
    platform: str | None
    device_model: str | None


class TransactionResponse(BaseModel):
    payment_id: str
    status: str
    purchase_type: str
    gateway_type: str
    currency: str
    amount: str | None
    created_at: datetime


class NodeResponse(BaseModel):
    uuid: str
    name: str
    address: str
    is_disabled: bool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _days_left(expire_at: datetime | None) -> int:
    """
    Остаток в днях, округлённый вверх.

    Округление вниз давало ноль у любой подписки, которой осталось меньше
    суток: свежий суточный пробный период показывался как «0 дней» сразу
    после выдачи. Неполный день человек считает днём, поэтому вверх.
    """
    if expire_at is None:
        return 0
    now = datetime.now(timezone.utc)
    if expire_at.tzinfo is None:
        expire_at = expire_at.replace(tzinfo=timezone.utc)
    seconds = (expire_at - now).total_seconds()
    if seconds <= 0:
        return 0
    return math.ceil(seconds / 86400)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Списочные выборки для внешней аналитики
# ---------------------------------------------------------------------------
#
# Объявлены выше '/users/{telegram_id}' и его соседей: FastAPI разбирает
# роуты по порядку, и при обратном порядке 'list' уехало бы в обработчик
# по telegram_id и не разобралось как число.

_LIST_LIMIT_MAX = 1000


def _list_limit(limit: int) -> int:
    return max(1, min(limit, _LIST_LIMIT_MAX))


def _enum_value(value: Any) -> str:
    """
    Значение перечисления строкой.

    Слой преобразования в dto местами оставляет такие поля обычной
    строкой, а местами — членом перечисления, и по полю этого не видно.
    Все они наследуют StrEnum, поэтому str() даёт значение в обоих
    случаях, а обращение к '.value' падало бы на половине.
    """
    return str(value)


def _nested(value: Any) -> dict[str, Any]:
    """
    Вложенный dto как есть, без разбора на поля.

    Служебные ключи отслеживания изменений выкидываем: они начинаются с
    подчёркивания, снаружи не значат ничего и только путали бы.
    """
    data = jsonable_encoder(value)
    if not isinstance(data, dict):
        return {}
    return {key: item for key, item in data.items() if not key.startswith("_")}


class UserListItem(BaseModel):
    """Пользователь в списочной выдаче."""

    id: int
    telegram_id: int | None = None
    username: str | None = None
    # Метка рекламного размещения, по которому человек пришёл. Без неё
    # выдача теряет половину смысла: связать людей с закупкой больше нечем.
    ad_link_id: int | None = None
    created_at: datetime
    updated_at: datetime
    is_blocked: bool
    is_bot_blocked: bool
    is_trial_available: bool
    auth_type: str
    paid_referrals_count: int


class SubscriptionListItem(BaseModel):
    """Подписка в списочной выдаче."""

    id: int
    user_id: int
    status: str
    # Триал и оплата — разные события, и считать их вместе нельзя.
    is_trial: bool
    created_at: datetime
    updated_at: datetime
    expire_at: datetime
    tag: str | None = None
    disabled_by_channel_leave: bool
    plan_snapshot: dict[str, Any]


class TransactionListItem(BaseModel):
    """Транзакция в списочной выдаче."""

    id: int
    user_id: int
    payment_id: str
    status: str
    purchase_type: str
    gateway_type: str
    currency: str
    # Тестовые и отменённые здесь не отсекаются — что считать выручкой,
    # решает спрашивающий. Но без этих двух полей отсечь было бы нечем.
    is_test: bool
    is_gift: bool
    created_at: datetime
    pricing: dict[str, Any]
    plan_snapshot: dict[str, Any]


@router.get(
    "/users/list",
    response_model=list[UserListItem],
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def users_list(
    user_dao: FromDishka[UserDao],
    updated_after: datetime | None = None,
    cursor: int = 0,
    limit: int = 500,
) -> list[UserListItem]:
    """
    Пользователи пачкой, для внешнего инкрементального сбора.

    Ручки по одному telegram_id для этого не годятся: чтобы посчитать
    движение по всей базе, внешнему инструменту пришлось бы опросить
    каждого человека отдельно, и с ростом бота такой сбор перестал бы
    укладываться в расписание.

    Без 'updated_after' отдаём с начала — это первый прогон. Дальше
    спрашивающий передаёт последнюю виденную дату и забирает только
    изменившееся, то есть десятки строк вместо всей базы.

    Почта, хэши пароля и реферальный код наружу не уходят: инструменту
    закупки рекламы персональные данные не нужны, а значит и попадать к
    нему не должны.

    Пусто — это '200' и пустой список: «ничего не изменилось» нормальный
    ответ, а не ошибка. Признак «есть ли ещё» виден по длине: пришло
    меньше 'limit' — значит конец.
    """
    users = await user_dao.list_since(
        since=updated_after,
        after_id=cursor,
        limit=_list_limit(limit),
    )

    return [
        UserListItem(
            id=user.id,
            telegram_id=user.telegram_id,
            username=user.username,
            ad_link_id=user.ad_link_id,
            created_at=user.created_at or datetime.now(timezone.utc),
            updated_at=user.updated_at or datetime.now(timezone.utc),
            is_blocked=user.is_blocked,
            is_bot_blocked=user.is_bot_blocked,
            is_trial_available=user.is_trial_available,
            auth_type=_enum_value(user.auth_type),
            paid_referrals_count=user.paid_referrals_count,
        )
        for user in users
    ]


@router.get(
    "/subscriptions/list",
    response_model=list[SubscriptionListItem],
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def subscriptions_list(
    subscription_dao: FromDishka[SubscriptionDao],
    updated_after: datetime | None = None,
    cursor: int = 0,
    limit: int = 500,
) -> list[SubscriptionListItem]:
    """
    Подписки пачкой, для внешнего инкрементального сбора.

    Статус отдаём тот, что лежит в базе, а не вычисленный на ходу: по
    'expire_at' спрашивающий посчитает уход сам и на любую нужную ему
    дату, а подменённый статус этого уже не позволит.

    'plan_snapshot' отдаём целиком, не разбирая: что именно оттуда
    понадобится, знает спрашивающий, и боту не нужно это угадывать.
    """
    subscriptions = await subscription_dao.list_since(
        since=updated_after,
        after_id=cursor,
        limit=_list_limit(limit),
    )

    return [
        SubscriptionListItem(
            id=sub.id,
            user_id=sub.user_id,
            status=_enum_value(sub.status),
            is_trial=sub.is_trial,
            created_at=sub.created_at or datetime.now(timezone.utc),
            updated_at=sub.updated_at or datetime.now(timezone.utc),
            expire_at=sub.expire_at,
            tag=sub.tag,
            disabled_by_channel_leave=sub.disabled_by_channel_leave,
            plan_snapshot=_nested(sub.plan_snapshot),
        )
        for sub in subscriptions
    ]


@router.get(
    "/transactions/list",
    response_model=list[TransactionListItem],
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def transactions_list(
    transaction_dao: FromDishka[TransactionDao],
    created_after: datetime | None = None,
    cursor: int = 0,
    limit: int = 500,
) -> list[TransactionListItem]:
    """
    Транзакции пачкой, для внешнего инкрементального сбора.

    Фильтр по 'created_at', а не по 'updated_at': завершённая транзакция
    больше не меняется, и дата создания — единственная, по которой её
    осмысленно догонять.

    'pricing' и 'plan_snapshot' отдаём как есть.
    """
    transactions = await transaction_dao.list_since(
        since=created_after,
        after_id=cursor,
        limit=_list_limit(limit),
    )

    return [
        TransactionListItem(
            id=transaction.id,
            user_id=transaction.user_id,
            payment_id=str(transaction.payment_id),
            status=_enum_value(transaction.status),
            purchase_type=_enum_value(transaction.purchase_type),
            gateway_type=_enum_value(transaction.gateway_type),
            currency=_enum_value(transaction.currency),
            is_test=transaction.is_test,
            is_gift=transaction.is_gift,
            created_at=transaction.created_at or datetime.now(timezone.utc),
            pricing=_nested(transaction.pricing),
            plan_snapshot=_nested(transaction.plan_snapshot),
        )
        for transaction in transactions
    ]


class AdLinkUserListItem(BaseModel):
    """Переход по рекламной ссылке."""

    id: int
    ad_link_id: int
    user_telegram_id: int
    bonus_issued: bool
    created_at: datetime


class PromocodeActivationListItem(BaseModel):
    """Активация промокода."""

    id: int
    promocode_id: int
    # Код строкой: по нему активация связывается с размещением, а
    # внутренний id промокода снаружи не значит ничего.
    code: str
    user_id: int
    activated_at: datetime


@router.get(
    "/ad-link-users/list",
    response_model=list[AdLinkUserListItem],
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def ad_link_users_list(
    ad_link_dao: FromDishka[AdLinkDao],
    created_after: datetime | None = None,
    cursor: int = 0,
    limit: int = 500,
) -> list[AdLinkUserListItem]:
    """
    Журнал переходов по рекламным ссылкам.

    Отдаётся отдельно от 'users/list' потому, что это разные факты.
    'users.ad_link_id' отвечает на вопрос «по какой ссылке человек
    зарегистрировался» и у вернувшегося пользователя пуст — метка там
    ставится только при регистрации. Журнал же помнит каждый переход, в
    том числе тех, кто сервис уже знал, а такие платят чаще. Без журнала
    именно этот сегмент выпадал бы из атрибуции.

    Кто из перешедших зарегистрировался тем же переходом, видно без
    сравнения дат: у такого человека 'users.ad_link_id' равен
    'ad_link_id' этой строки. У вернувшегося он пуст или указывает на
    другую ссылку.

    Фильтр по 'created_at': строки журнала после записи не меняются.
    """
    clicks = await ad_link_dao.list_users_since(
        since=created_after,
        after_id=cursor,
        limit=_list_limit(limit),
    )

    return [
        AdLinkUserListItem(
            id=click.id,
            ad_link_id=click.ad_link_id,
            user_telegram_id=click.user_telegram_id,
            bonus_issued=click.bonus_issued,
            created_at=click.created_at or datetime.now(timezone.utc),
        )
        for click in clicks
    ]


@router.get(
    "/promocode-activations/list",
    response_model=list[PromocodeActivationListItem],
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def promocode_activations_list(
    promocode_dao: FromDishka[PromocodeDao],
    activated_after: datetime | None = None,
    cursor: int = 0,
    limit: int = 500,
) -> list[PromocodeActivationListItem]:
    """
    Журнал активаций промокодов.

    Своего признака «подозрительная активация» у бота нет, и заводить
    его пока не стали: правило, что считать накруткой, будет меняться по
    мере того, как на данные насмотрятся, а гонять из-за гипотезы правки
    в боевой сервис незачем. Поэтому отдаём факты, а трактовку оставляем
    спрашивающему — если правило устоится, посчитаем его здесь один раз.

    Код промокода едет вместе с активацией, чтобы связать её с
    размещением можно было без второго справочника.
    """
    activations = await promocode_dao.list_activations_since(
        since=activated_after,
        after_id=cursor,
        limit=_list_limit(limit),
    )

    return [
        PromocodeActivationListItem(
            id=activation.id,
            promocode_id=activation.promocode_id,
            code=activation.code,
            user_id=activation.user_id,
            activated_at=activation.activated_at,
        )
        for activation in activations
    ]


@router.get(
    "/users/{telegram_id}",
    response_model=UserResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def get_user(
    telegram_id: int,
    user_dao: FromDishka[UserDao],
) -> UserResponse:
    user = await user_dao.get_by_telegram_id(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return UserResponse(
        id=user.id or 0,
        telegram_id=user.telegram_id,
        username=user.username or "",
        name=user.name or "",
        points=getattr(user, "points", 0),
        is_blocked=getattr(user, "is_blocked", False),
        created_at=user.created_at or datetime.now(timezone.utc),
        personal_discount=getattr(user, "personal_discount", 0),
        # С учётом срока: сырое поле называло сгоревшую скидку живой.
        purchase_discount=PricingService.get_live_purchase_discount(user),
    )


@router.get(
    "/subscriptions/{telegram_id}",
    response_model=SubscriptionResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def get_subscription(
    telegram_id: int,
    subscription_dao: FromDishka[SubscriptionDao],
    sdk: FromDishka[RemnawaveSDK],
) -> SubscriptionResponse:
    sub = await subscription_dao.get_current_by_telegram_id(telegram_id)
    if not sub:
        raise HTTPException(status_code=404, detail="No active subscription found")

    used_bytes = 0
    if sub.user_remna_id:
        try:
            remna_user = await sdk.users.get_user_by_uuid(uuid=str(sub.user_remna_id))
            used_bytes = getattr(remna_user, "used_traffic_bytes", 0) or 0
        except Exception:
            pass

    return SubscriptionResponse(
        id=sub.id or 0,
        status=sub.current_status.value.lower(),
        is_trial=sub.is_trial,
        expire_at=sub.expire_at,
        days_left=_days_left(sub.expire_at),
        traffic_limit=sub.traffic_limit,
        device_limit=sub.device_limit,
        url=sub.url,
        plan_tag=sub.tag,
        used_traffic_bytes=used_bytes,
    )


@router.get(
    "/plans",
    response_model=list[PlanResponse],
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def get_plans(
    plan_dao: FromDishka[PlanDao],
    user_dao: FromDishka[UserDao],
    get_available: FromDishka[GetAvailablePlans],
    telegram_id: int | None = None,
) -> list[PlanResponse]:
    trial = await plan_dao.get_active_trial_plans()

    # Без telegram_id вернуть можно только общедоступные планы: раньше
    # отдавались вообще все, и в кабинете каждый видел закрытые тарифы —
    # и с доступом по списку, и по ссылке.
    if telegram_id is None:
        regular = [p for p in await plan_dao.get_active_plans() if p.availability == PlanAvailability.ALL]
    else:
        user = await user_dao.get_by_telegram_id(telegram_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        regular = await get_available.system(user)

    # Trial plans first, then regular — consistent with bot display order
    plans = trial + regular
    result = []
    for p in plans:
        durations = [
            PlanDurationResponse(
                id=d.id or 0,
                days=d.days,
                prices=[
                    PlanPriceResponse(
                        currency=pr.currency.value,
                        price=str(pr.price),
                    )
                    for pr in d.prices
                ],
            )
            for d in p.durations
        ]
        result.append(
            PlanResponse(
                id=p.id or 0,
                name=p.name,
                type=p.type.value.lower(),
                traffic_limit=p.traffic_limit,
                device_limit=p.device_limit,
                availability=p.availability.value.lower(),
                allowed_user_ids=p.allowed_telegram_ids or [],
                durations=durations,
            )
        )
    return result


@router.get(
    "/users/{telegram_id}/plans",
    response_model=list[PlanResponse],
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def get_user_plans(
    telegram_id: int,
    user_dao: FromDishka[UserDao],
    plan_dao: FromDishka[PlanDao],
    get_available_plans: FromDishka[GetAvailablePlans],
    get_available_trial: FromDishka[GetAvailableTrial],
    trial_tag: str | None = None,
) -> list[PlanResponse]:
    user = await user_dao.get_by_telegram_id(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    regular = await get_available_plans.system(user)

    if trial_tag:
        # Свой пробный период вызывающей стороны: пробный план в боте может
        # быть только один, поэтому короткий период для сайта заведён обычным
        # планом с доступом по ссылке. Ищем его по тегу и отдаём по тому же
        # условию, по которому активация его и выдаст, — иначе кабинет
        # показывал бы чужой план на 7 дней, а выдавал свой на один.
        wanted = trial_tag.strip().lower()
        candidates = await plan_dao.get_active_trial_plans()
        candidates += await plan_dao.get_active_plans()
        tagged = next((p for p in candidates if (p.tag or "").strip().lower() == wanted), None)
        trial = tagged if user.is_trial_available else None
    else:
        trial = await get_available_trial.system(user)

    plans = ([trial] if trial else []) + (regular or [])

    result = []
    for p in plans:
        durations = [
            PlanDurationResponse(
                id=d.id or 0,
                days=d.days,
                prices=[
                    PlanPriceResponse(
                        currency=pr.currency.value,
                        price=str(pr.price),
                    )
                    for pr in d.prices
                ],
            )
            for d in p.durations
        ]
        result.append(
            PlanResponse(
                id=p.id or 0,
                name=p.name,
                type=p.type.value.lower(),
                traffic_limit=p.traffic_limit,
                device_limit=p.device_limit,
                availability=p.availability.value.lower(),
                allowed_user_ids=p.allowed_telegram_ids or [],
                durations=durations,
            )
        )
    return result


@router.get(
    "/transactions/{telegram_id}",
    response_model=list[TransactionResponse],
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def get_transactions(
    telegram_id: int,
    transaction_dao: FromDishka[TransactionDao],
    user_dao: FromDishka[UserDao],
) -> list[TransactionResponse]:
    # get_by_user ждёт внутренний id пользователя, а не telegram_id:
    # передача telegram_id молча возвращала пустой список.
    user = await user_dao.get_by_telegram_id(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    transactions = await transaction_dao.get_by_user(user.id or 0)
    return [
        TransactionResponse(
            payment_id=str(t.payment_id),
            status=t.status.value.lower(),
            purchase_type=t.purchase_type.value.lower(),
            gateway_type=t.gateway_type.value.lower(),
            currency=t.currency.value,
            amount=str(t.pricing.final_amount) if t.pricing else None,
            created_at=t.created_at or datetime.now(timezone.utc),
        )
        for t in transactions
    ]


class ReferralEntryResponse(BaseModel):
    username: str | None
    name: str
    level: int
    joined_at: datetime


class ReferralStatsResponse(BaseModel):
    referral_code: str
    invited_count: int
    earned_days: int
    referrals: list[ReferralEntryResponse]


@router.get(
    "/referrals/{telegram_id}",
    response_model=ReferralStatsResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def get_referral_stats(
    telegram_id: int,
    user_dao: FromDishka[UserDao],
    referral_dao: FromDishka[ReferralDao],
) -> ReferralStatsResponse:
    user = await user_dao.get_by_telegram_id(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    referrals = await referral_dao.get_referrals_list(user.id or 0)
    # Метода get_total_rewards_amount в ReferralDao нет — обращение к нему
    # роняло весь эндпоинт с AttributeError, и кабинет показывал пустую
    # страницу рефералов вместо статистики.
    stats = await referral_dao.get_user_referral_stats(user.id or 0)
    earned_days = stats.reward_days

    entries = [
        ReferralEntryResponse(
            username=ref.referred.username,
            name=ref.referred.name or "",
            level=int(ref.level),
            joined_at=ref.referred.created_at or datetime.now(timezone.utc),
        )
        for ref in referrals
    ]

    return ReferralStatsResponse(
        referral_code=user.referral_code or "",
        invited_count=len(entries),
        earned_days=earned_days,
        referrals=entries,
    )


@router.get(
    "/nodes",
    response_model=list[NodeResponse],
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def get_nodes(
    sdk: FromDishka[RemnawaveSDK],
) -> list[NodeResponse]:
    try:
        nodes = await sdk.nodes.get_all()
        return [
            NodeResponse(
                uuid=str(getattr(n, "uuid", "")),
                name=getattr(n, "name", ""),
                address=getattr(n, "address", getattr(n, "host", "")),
                is_disabled=getattr(n, "is_disabled", False),
            )
            for n in (nodes or [])
        ]
    except Exception:
        return []


class AddDaysRequest(BaseModel):
    days: int


class SetDiscountRequest(BaseModel):
    discount: int  # 0–100


class SetDiscountResponse(BaseModel):
    discount: int


@router.patch(
    "/users/{telegram_id}/set-discount",
    response_model=SetDiscountResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def set_user_discount(
    telegram_id: int,
    body: SetDiscountRequest,
    user_dao: FromDishka[UserDao],
    set_discount: FromDishka[SetUserPersonalDiscount],
) -> SetDiscountResponse:
    if not (0 <= body.discount <= 100):
        raise HTTPException(status_code=400, detail="discount must be 0–100")

    user = await user_dao.get_by_telegram_id(telegram_id)
    if not user or user.id is None:
        raise HTTPException(status_code=404, detail="User not found")

    try:
        await set_discount.system(SetUserPersonalDiscountDto(user_id=user.id, discount=body.discount))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return SetDiscountResponse(discount=body.discount)


class AddDaysResponse(BaseModel):
    days_added: int


@router.post(
    "/subscriptions/{telegram_id}/add-days",
    response_model=AddDaysResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def add_subscription_days(
    telegram_id: int,
    body: AddDaysRequest,
    user_dao: FromDishka[UserDao],
    add_duration: FromDishka[AddSubscriptionDuration],
) -> AddDaysResponse:
    if body.days <= 0:
        raise HTTPException(status_code=400, detail="days must be positive")

    # DTO ждёт локальный id пользователя, а снаружи приходит telegram_id —
    # как и в остальных эндпоинтах файла, резолвим его здесь.
    user = await user_dao.get_by_telegram_id(telegram_id)
    if not user or user.id is None:
        raise HTTPException(status_code=404, detail="User not found")

    try:
        await add_duration.system(AddSubscriptionDurationDto(user_id=user.id, days=body.days))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return AddDaysResponse(days_added=body.days)


class ActivateFreePlanResponse(BaseModel):
    url: str | None
    expire_at: datetime | None
    days_left: int


@router.post(
    "/subscriptions/{telegram_id}/activate-free",
    response_model=ActivateFreePlanResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def activate_free_plan(
    telegram_id: int,
    activate_free: FromDishka[ActivateFreePlan],
    user_dao: FromDishka[UserDao],
    plan_tag: str | None = None,
) -> ActivateFreePlanResponse:
    user = await user_dao.get_by_telegram_id(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    try:
        sub = await activate_free.system(
            ActivateFreePlanDto(telegram_id=telegram_id, plan_tag=plan_tag)
        )
    except ValueError as e:
        msg = str(e)
        status_code = 404 if "not found" in msg.lower() else 409
        raise HTTPException(status_code=status_code, detail=msg)
    return ActivateFreePlanResponse(
        url=sub.url,
        expire_at=sub.expire_at,
        days_left=_days_left(sub.expire_at),
    )


@router.get(
    "/subscriptions/{telegram_id}/devices",
    response_model=list[DeviceResponse],
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def get_user_devices(
    telegram_id: int,
    subscription_dao: FromDishka[SubscriptionDao],
    remnawave: FromDishka[Remnawave],
) -> list[DeviceResponse]:
    sub = await subscription_dao.get_current_by_telegram_id(telegram_id)
    if not sub or not sub.user_remna_id:
        raise HTTPException(status_code=404, detail="No active subscription found")
    devices = await remnawave.get_devices(sub.user_remna_id)
    return [
        DeviceResponse(
            hwid=d.hwid,
            platform=getattr(d, "platform", None),
            device_model=getattr(d, "device_model", None),
        )
        for d in (devices or [])
    ]


@router.delete(
    "/subscriptions/{telegram_id}/devices/{hwid}",
    status_code=204,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def delete_user_device(
    telegram_id: int,
    hwid: str,
    delete_device: FromDishka[DeleteUserDevice],
    user_dao: FromDishka[UserDao],
) -> None:
    user = await user_dao.get_by_telegram_id(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    try:
        await delete_device.system(DeleteUserDeviceDto(user_id=user.id or 0, hwid=hwid))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post(
    "/subscriptions/{telegram_id}/reissue",
    status_code=204,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def reissue_subscription(
    telegram_id: int,
    reissue: FromDishka[ReissueSubscription],
    user_dao: FromDishka[UserDao],
) -> None:
    user = await user_dao.get_by_telegram_id(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    try:
        await reissue(user, None)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ---------------------------------------------------------------------------
# Докупка устройства
# ---------------------------------------------------------------------------

# Платить звёздами можно только внутри телеграма, поэтому сайту их не
# предлагаем: кнопка, которая никуда не ведёт, хуже её отсутствия.
_WEB_EXCLUDED_GATEWAYS = frozenset({PaymentGatewayType.TELEGRAM_STARS})


class DeviceAddonMethodResponse(BaseModel):
    type: str
    amount: str
    currency: str


class DeviceAddonResponse(BaseModel):
    # Почему нельзя, если нельзя: OK, UNLIMITED, CEILING, NOTHING_TO_PAY,
    # NO_METHODS. Что из этого показать человеку — дело кабинета.
    state: str
    available: bool
    current_limit: int
    new_total: int
    max_devices: int
    days_left: int
    expire_at: datetime | None
    amount_rub: str
    monthly_rub: int
    monthly_total_rub: str
    methods: list[DeviceAddonMethodResponse]


class CreateDeviceAddonRequest(BaseModel):
    gateway_type: str
    return_url: str | None = None


class CreateDeviceAddonResponse(BaseModel):
    payment_id: str
    payment_url: str | None
    amount: str
    currency: str
    new_total: int
    days_left: int


@router.get(
    "/subscriptions/{telegram_id}/devices/addon",
    response_model=DeviceAddonResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def get_device_addon_offer(
    telegram_id: int,
    user_dao: FromDishka[UserDao],
    get_offer: FromDishka[GetDeviceAddonOffer],
) -> DeviceAddonResponse:
    """
    Сколько стоит следующее устройство и чем за него можно заплатить.

    Считает тот же сценарий, что и экран в боте. Свой расчёт на стороне
    кабинета однажды назвал бы за одно и то же другую цену — ровно то
    расхождение, ради устранения которого тарифы сведены к одной формуле.
    """
    user = await user_dao.get_by_telegram_id(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    try:
        offer = await get_offer(
            user, GetDeviceAddonOfferDto(exclude_gateways=_WEB_EXCLUDED_GATEWAYS)
        )
    except DeviceAddonError as e:
        raise HTTPException(status_code=404, detail=str(e))

    return DeviceAddonResponse(
        state=offer.state,
        available=offer.can_pay,
        current_limit=offer.current_limit,
        new_total=offer.new_total,
        max_devices=offer.max_devices,
        days_left=offer.days_left,
        expire_at=offer.expire_at,
        amount_rub=str(offer.amount_rub),
        monthly_rub=offer.monthly_rub,
        monthly_total_rub=str(offer.monthly_total_rub),
        methods=[
            DeviceAddonMethodResponse(
                type=m.gateway_type.value.lower(),
                amount=str(m.amount),
                currency=m.currency,
            )
            for m in offer.methods
        ],
    )


@router.post(
    "/subscriptions/{telegram_id}/devices/addon",
    response_model=CreateDeviceAddonResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def create_device_addon_payment(
    telegram_id: int,
    body: CreateDeviceAddonRequest,
    user_dao: FromDishka[UserDao],
    create_addon_payment: FromDishka[CreateDeviceAddonPayment],
    event_publisher: FromDishka[EventPublisher],
    config: FromDishka[AppConfig],
) -> CreateDeviceAddonResponse:
    """
    Счёт на одно дополнительное устройство.

    Сумму снаружи не принимаем: её считает сценарий. Иначе цену назначал бы
    тот, кто зовёт ручку.
    """
    user = await user_dao.get_by_telegram_id(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    try:
        gateway_type = PaymentGatewayType(body.gateway_type.upper())
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Unknown gateway type: {body.gateway_type}")

    if gateway_type in _WEB_EXCLUDED_GATEWAYS:
        raise HTTPException(
            status_code=400,
            detail=f"Gateway '{body.gateway_type}' is not available outside Telegram",
        )

    try:
        result = await create_addon_payment(
            user,
            CreateDeviceAddonPaymentDto(
                gateway_type=gateway_type,
                return_url=body.return_url,
                source="web",
            ),
        )
    except DeviceAddonError as e:
        # Не ошибка запроса: спросить было можно, но докупать нечего —
        # кончились оплаченные дни, упёрлись в потолок, безлимит. Владельца
        # этим не будим: отказ ожидаемый, платёж не создавался.
        logger.info(f"{user.log} Web device purchase refused: {e}")
        raise HTTPException(status_code=409, detail=str(e))
    except Exception as e:
        await _report_payment_failure(
            e,
            what="Web device payment creation",
            user=user,
            event_publisher=event_publisher,
            config=config,
        )
        raise HTTPException(status_code=502, detail=f"Payment creation failed: {e}")

    return CreateDeviceAddonResponse(
        payment_id=result.payment_id,
        payment_url=result.payment_url,
        amount=str(result.amount),
        currency=result.currency,
        new_total=result.new_total,
        days_left=result.days_left,
    )


class CreateUserRequest(BaseModel):
    telegram_id: int
    username: str | None = None
    name: str
    # Код рекламной или реферальной ссылки, по которой человек пришёл.
    # Сайт достаёт его из cookie, поставленной посадочной страницей.
    attribution_code: str | None = None


class CreateUserResponse(BaseModel):
    telegram_id: int
    created: bool


@router.post(
    "/users",
    response_model=CreateUserResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def create_user(
    body: CreateUserRequest,
    user_dao: FromDishka[UserDao],
    ad_link_dao: FromDishka[AdLinkDao],
    referral_dao: FromDishka[ReferralDao],
    uow: FromDishka[UnitOfWork],
) -> CreateUserResponse:
    existing = await user_dao.get_by_telegram_id(body.telegram_id)
    if existing:
        return CreateUserResponse(telegram_id=body.telegram_id, created=False)

    referral_code = hashlib.sha256(str(body.telegram_id).encode()).hexdigest()[:8]
    user_dto = UserDto(
        telegram_id=body.telegram_id,
        name=body.name,
        username=body.username,
        referral_code=referral_code,
    )
    async with uow:
        created = await user_dao.create(user_dto)
        await uow.commit()

    if body.attribution_code:
        await _attach_attribution(
            body.attribution_code,
            created or user_dto,
            body.telegram_id,
            ad_link_dao,
            user_dao,
            referral_dao,
            uow,
        )

    return CreateUserResponse(telegram_id=body.telegram_id, created=True)


async def _attach_attribution(
    code: str,
    new_user: UserDto,
    telegram_id: int,
    ad_link_dao: AdLinkDao,
    user_dao: UserDao,
    referral_dao: ReferralDao,
    uow: UnitOfWork,
) -> None:
    """
    Привязывает свежего пользователя к рекламной ссылке или пригласившему.

    Раньше это умел только deep link в боте, и человек, пришедший по той же
    ссылке, но зарегистрировавшийся на сайте, для рекламы не существовал:
    переход был, а в воронке ноль. Отсюда же вырастут партнёрские выплаты —
    без этой привязки платить будет не за что.

    Сбой привязки не отменяет регистрацию: аккаунт уже создан, и потерять
    его из-за неудачной записи в статистику было бы хуже.
    """
    try:
        link = await ad_link_dao.get_by_code(code)
        if link is not None and link.is_active:
            async with uow:
                await ad_link_dao.register_user_click(link.id, telegram_id)
                await uow.commit()
            logger.info(f"Attribution: user '{telegram_id}' attached to ad link '{code}'")
            return

        referrer = await user_dao.get_by_referral_code(code)
        if (
            referrer is not None
            and referrer.id is not None
            and new_user.id is not None
            and referrer.id != new_user.id
        ):
            existing = await referral_dao.get_by_referred_id(new_user.id)
            if existing is None:
                referrer_parent = await referral_dao.get_by_referred_id(referrer.id)
                level = ReferralLevel.SECOND if referrer_parent else ReferralLevel.FIRST
                async with uow:
                    await referral_dao.create_referral(
                        ReferralDto(
                            level=level,
                            referrer=referrer,
                            referred=new_user,
                        )
                    )
                    await uow.commit()
                logger.info(f"Attribution: user '{telegram_id}' attached to referrer '{code}'")
            return

        logger.debug(f"Attribution: code '{code}' not found, nothing attached")
    except Exception as e:
        logger.warning(f"Attribution by code '{code}' failed for '{telegram_id}': {e}")


@router.delete(
    "/users/{telegram_id}",
    status_code=204,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def delete_user(
    telegram_id: int,
    user_dao: FromDishka[UserDao],
    subscription_dao: FromDishka[SubscriptionDao],
    sdk: FromDishka[RemnawaveSDK],
    uow: FromDishka[UnitOfWork],
) -> None:
    user = await user_dao.get_by_telegram_id(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # 1. Delete VPN account from Remnawave panel
    sub = await subscription_dao.get_current_by_telegram_id(telegram_id)
    if sub and sub.user_remna_id:
        try:
            await sdk.users.delete_user(uuid=str(sub.user_remna_id))
        except Exception:
            pass  # Continue even if Remnawave is unavailable

    # 2. Delete user from bot database
    # delete() принимает внутренний id, telegram_id здесь не подходит.
    async with uow:
        await user_dao.delete(user.id or 0)
        await uow.commit()


class MigrateTelegramRequest(BaseModel):
    new_telegram_id: int


class MigrateTelegramResponse(BaseModel):
    migrated: bool
    message: str


@router.post(
    "/users/{old_telegram_id}/migrate-telegram",
    response_model=MigrateTelegramResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def migrate_telegram(
    old_telegram_id: int,
    body: MigrateTelegramRequest,
    user_dao: FromDishka[UserDao],
    ad_link_dao: FromDishka[AdLinkDao],
    subscription_dao: FromDishka[SubscriptionDao],
    remnawave: FromDishka[Remnawave],
    sdk: FromDishka[RemnawaveSDK],
    uow: FromDishka[UnitOfWork],
) -> MigrateTelegramResponse:
    """
    Свести виртуальный аккаунт кабинета с настоящим при привязке Telegram.

    Каждая ветка — одна транзакция с одним коммитом. Сессия на запрос одна, и
    раньше промежуточный коммит при начислении дней уносил в базу всё, что
    успело накопиться, — а удаление аккаунта шло следом отдельно. Упади оно,
    дни уже начислены, и повторная привязка начислила бы их второй раз.

    Удаление аккаунта больше ничего не уносит с собой: платежи и всё, что на
    них опирается, переезжает на настоящий аккаунт до удаления — см.
    UserDao.reassign_dependents.
    """
    user = await user_dao.get_by_telegram_id(old_telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    conflict = await user_dao.get_by_telegram_id(body.new_telegram_id)
    if not conflict:
        return await _migrate_without_conflict(
            user, old_telegram_id, body.new_telegram_id, user_dao, ad_link_dao,
            subscription_dao, remnawave, uow,
        )

    virtual_sub = await subscription_dao.get_current_by_telegram_id(old_telegram_id)
    real_sub = await subscription_dao.get_current_by_telegram_id(body.new_telegram_id)
    log_prefix = f"Merge '{old_telegram_id}' -> '{body.new_telegram_id}'"

    try:
        # Ветка А: у телеграм-аккаунта своей подписки нет. Веб-подписка
        # переезжает целиком, с тем же user_remna_id — ссылка, которую
        # человек уже добавил в приложение, продолжает работать.
        if virtual_sub and virtual_sub.id and not real_sub:
            async with uow:
                # Привязка к рекламе лежит по telegram_id, а он меняется с
                # псевдо-id сайта на настоящий. Без переноса партнёр теряет
                # долю с оплат того, кого сам привёл.
                await ad_link_dao.move_user(old_telegram_id, body.new_telegram_id)
                moved = await user_dao.reassign_dependents(user.id or 0, conflict.id or 0)
                await subscription_dao.move_to_user(virtual_sub.id, conflict.id or 0)
                await user_dao.set_current_subscription_by_id(conflict.id or 0, virtual_sub.id)
                await user_dao.delete(user.id or 0)
                await uow.commit()

            logger.info(f"{log_prefix}: subscription moved whole, dependents {moved}")

            # Ссылка привязана к uuid и работает под любым именем, поэтому
            # неудачу переименования не считаем провалом слияния.
            try:
                await remnawave.rename_user(user=conflict, uuid=virtual_sub.user_remna_id)
            except Exception as e:
                logger.warning(
                    f"{log_prefix}: failed to rename Remnawave user "
                    f"'{virtual_sub.user_remna_id}': {e}"
                )
            return MigrateTelegramResponse(migrated=True, message="Merged with existing account")

        # Ветка Б: подписки у обоих — или у веб-аккаунта её нет вовсе.
        carried_days = _days_left(virtual_sub.expire_at) if (virtual_sub and real_sub) else 0
        took_plan = False

        async with uow:
            await ad_link_dao.move_user(old_telegram_id, body.new_telegram_id)
            moved = await user_dao.reassign_dependents(user.id or 0, conflict.id or 0)

            if virtual_sub and real_sub and carried_days > 0:
                now = datetime_now()

                # Раньше переносились только дни, а тариф оставался от
                # телеграм-аккаунта: купленные в кабинете полгода Solo ложились
                # на импортированный тариф с 5 ГБ, человек упирался в лимит и
                # видел «подписка не активна». Тариф переносим целиком, если
                # он не хуже — понижать нельзя.
                if plan_source(virtual_sub, real_sub, now) == "virtual":
                    took_plan = True
                    real_sub.plan_snapshot = virtual_sub.plan_snapshot
                    real_sub.traffic_limit = virtual_sub.traffic_limit
                    real_sub.device_limit = virtual_sub.device_limit
                    real_sub.extra_devices = virtual_sub.extra_devices
                    real_sub.traffic_limit_strategy = virtual_sub.traffic_limit_strategy
                    real_sub.tag = virtual_sub.tag
                    real_sub.internal_squads = virtual_sub.internal_squads
                    real_sub.external_squad = virtual_sub.external_squad
                    real_sub.is_trial = virtual_sub.is_trial

                real_sub.expire_at = merged_expire_at(real_sub.expire_at, carried_days, now)

                # В панель — до коммита. Не дошло — откатываем всё и ничего не
                # удаляем: лучше два аккаунта, чем оплаченное, которое не
                # работает. Повтор безопасен: значения абсолютные и считаются
                # заново от неизменившейся базы.
                updated = await remnawave.update_user(
                    user=conflict,
                    uuid=real_sub.user_remna_id,
                    subscription=real_sub,
                )
                real_sub.status = SubscriptionStatus(updated.status)
                await subscription_dao.update(real_sub)

            await user_dao.delete(user.id or 0)
            await uow.commit()

    except AccountMergeConflictError as e:
        logger.warning(f"{log_prefix}: refused, needs manual review: {e}")
        raise HTTPException(
            status_code=409,
            detail="Аккаунты нельзя объединить автоматически. Напишите в поддержку.",
        )
    except HTTPException:
        raise
    except Exception:
        # База откатилась целиком. Панель могла успеть получить новый срок и
        # тариф, если упал сам коммит, — повтор это выровняет.
        logger.exception(f"{log_prefix}: failed, database left unchanged")
        raise HTTPException(
            status_code=503,
            detail="Не удалось объединить аккаунты. Привязка отменена, попробуйте позже.",
        )

    logger.info(
        f"{log_prefix}: carried {carried_days} day(s), "
        f"plan {'taken from cabinet' if took_plan else 'kept'}, dependents {moved}"
    )

    # Лишний аккаунт в панели убираем уже после коммита: удаление в панели
    # не откатить, и делать его до того, как база согласилась, нельзя. Не
    # вышло — человек сохраняет доступ по обеим ссылкам, а в логе есть след.
    if virtual_sub and real_sub and virtual_sub.user_remna_id:
        try:
            await sdk.users.delete_user(uuid=str(virtual_sub.user_remna_id))
        except Exception as e:
            logger.warning(
                f"{log_prefix}: failed to delete leftover Remnawave user "
                f"'{virtual_sub.user_remna_id}': {e}"
            )

    message = (
        f"Merged with existing account, carried over {carried_days} days"
        if carried_days
        else "Merged with existing account"
    )
    return MigrateTelegramResponse(migrated=True, message=message)


async def _migrate_without_conflict(
    user: UserDto,
    old_telegram_id: int,
    new_telegram_id: int,
    user_dao: UserDao,
    ad_link_dao: AdLinkDao,
    subscription_dao: SubscriptionDao,
    remnawave: Remnawave,
    uow: UnitOfWork,
) -> MigrateTelegramResponse:
    """
    Телеграм-аккаунта в боте ещё нет: виртуальному просто меняется telegram_id.

    Аккаунт не удаляется, поэтому ничего и не теряется — платежи остаются на
    той же записи.
    """
    sub = await subscription_dao.get_current_by_telegram_id(old_telegram_id)

    user.telegram_id = new_telegram_id
    async with uow:
        await ad_link_dao.move_user(old_telegram_id, new_telegram_id)
        await user_dao.update(user)
        await uow.commit()

    # Имя в панели меняется с rs_{старый} на rs_{новый}. Ссылка привязана к
    # uuid, поэтому неудача доступ не рвёт — но оставляет имя, по которому
    # аккаунт больше не найти, так что пишем в лог.
    if sub and sub.user_remna_id:
        try:
            await remnawave.rename_user(user=user, uuid=sub.user_remna_id)
        except Exception as e:
            logger.warning(
                f"Failed to rename Remnawave user '{sub.user_remna_id}' "
                f"while migrating '{old_telegram_id}' to '{new_telegram_id}': {e}"
            )

    return MigrateTelegramResponse(migrated=True, message="Migrated successfully")


# ---------------------------------------------------------------------------
# Node quota
# ---------------------------------------------------------------------------


class NodeQuotaResponse(BaseModel):
    enabled: bool
    limit_gb: float
    used_gb: float
    free_gb: float
    used_bytes: int
    is_restricted: bool
    period_start: datetime | None


@router.get(
    "/node-quota/{telegram_id}",
    response_model=NodeQuotaResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def get_node_quota(
    telegram_id: int,
    node_quota_dao: FromDishka[NodeQuotaDao],
    config: FromDishka[AppConfig],
) -> NodeQuotaResponse:
    if not config.node_quota.enabled:
        return NodeQuotaResponse(
            enabled=False,
            limit_gb=0,
            used_gb=0,
            free_gb=0,
            used_bytes=0,
            is_restricted=False,
            period_start=None,
        )
    quota = await node_quota_dao.get_by_telegram_id(telegram_id)
    limit_gb = float(config.node_quota.monthly_limit_gb)
    used_bytes = quota.used_bytes if quota else 0
    used_gb = round(used_bytes / 1024**3, 2)
    free_gb = max(round(limit_gb - used_gb, 2), 0)
    return NodeQuotaResponse(
        enabled=True,
        limit_gb=limit_gb,
        used_gb=used_gb,
        free_gb=free_gb,
        used_bytes=used_bytes,
        is_restricted=quota.is_restricted if quota else False,
        period_start=quota.period_start if quota else None,
    )


# ---------------------------------------------------------------------------
# Payment gateways & web payments
# ---------------------------------------------------------------------------


class GatewayResponse(BaseModel):
    type: str
    currency: str


class CreateWebPaymentRequest(BaseModel):
    telegram_id: int
    plan_id: int
    duration_days: int
    gateway_type: str
    return_url: str
    # Подарочная покупка: оплаченная подписка уходит не плательщику, а в
    # одноразовый промокод. По умолчанию False — обычная покупка.
    is_gift: bool = False
    # Продление на другой тариф, когда текущий больше не продаётся: сохранить
    # ли устройства сверх нового тарифа докупкой. По умолчанию да — молча
    # отнимать устройства нельзя. В остальных покупках не используется.
    keep_devices: bool = True


async def _plan_no_longer_sold(
    subscription,  # type: ignore[no-untyped-def]
    plans: list,
    match_plan: MatchPlan,
) -> bool:
    """
    Тариф подписки больше не продаётся — его нельзя продлить как есть.

    То же решение, что принимает экран продления в боте: ни совпадающего
    тарифа в каталоге, ни тарифа с тем же id. Так выглядят импортированные
    из старой системы подписки (IMPORTED, id -1) и любой снятый с продажи
    тариф. Пробный период сюда не относится — он не продлевается.
    """
    if subscription is None or subscription.is_trial or not subscription.plan_snapshot:
        return False
    matched = await match_plan.system(
        MatchPlanDto(plan_snapshot=subscription.plan_snapshot, plans=plans)
    )
    if matched:
        return False
    return not any(p.id == subscription.plan_snapshot.id for p in plans)


class RenewalQuoteDuration(BaseModel):
    days: int
    # Доплата за сохраняемые устройства до персональной скидки, в рублях.
    surcharge_rub: str


class RenewalQuotePlan(BaseModel):
    plan_id: int
    # Сколько устройств докупится к этому тарифу, чтобы ничего не отключилось.
    keep_devices: int
    durations: list[RenewalQuoteDuration]


class RenewalQuoteResponse(BaseModel):
    renew_new_plan: bool
    current_devices: int = 0
    recommended_plan_id: int | None = None
    plans: list[RenewalQuotePlan] = []


@router.get(
    "/users/{telegram_id}/renewal-quote",
    response_model=RenewalQuoteResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def get_renewal_quote(
    telegram_id: int,
    user_dao: FromDishka[UserDao],
    subscription_dao: FromDishka[SubscriptionDao],
    get_available_plans: FromDishka[GetAvailablePlans],
    match_plan: FromDishka[MatchPlan],
    pricing_service: FromDishka[PricingService],
) -> RenewalQuoteResponse:
    """
    Условия продления для кабинета, если текущий тариф больше не продаётся.

    Кабинет показывает цены сам, но доплату за сохраняемые устройства не
    считает: её формула живёт здесь, и вторая копия однажды назвала бы одну
    цену, а списала другую.
    """
    user = await user_dao.get_by_telegram_id(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    subscription = await subscription_dao.get_current_by_telegram_id(telegram_id)
    plans = await get_available_plans.system(user)
    if not await _plan_no_longer_sold(subscription, plans, match_plan):
        return RenewalQuoteResponse(renew_new_plan=False)

    current = subscription.device_limit  # type: ignore[union-attr]
    quoted = []
    for plan in plans:
        keep = devices_to_keep(current, plan.device_limit)
        quoted.append(
            RenewalQuotePlan(
                plan_id=plan.id or 0,
                keep_devices=keep,
                durations=[
                    RenewalQuoteDuration(
                        days=d.days,
                        surcharge_rub=str(
                            pricing_service.device_surcharge(plan, keep, d.days, Currency.RUB)
                            if keep
                            else 0
                        ),
                    )
                    for d in plan.durations
                ],
            )
        )

    return RenewalQuoteResponse(
        renew_new_plan=True,
        current_devices=current,
        recommended_plan_id=recommended_plan_id(plans, current),
        plans=quoted,
    )


class CreateWebPaymentResponse(BaseModel):
    payment_id: str
    payment_url: str | None


@router.get(
    "/gateways",
    response_model=list[GatewayResponse],
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def get_active_gateways(
    gateway_dao: FromDishka[PaymentGatewayDao],
) -> list[GatewayResponse]:
    gateways = await gateway_dao.get_all(only_active=True)
    return [
        GatewayResponse(type=g.type.value.lower(), currency=g.currency.value)
        for g in gateways
        if g.type != PaymentGatewayType.TELEGRAM_STARS
    ]


@router.post(
    "/payments",
    response_model=CreateWebPaymentResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def create_web_payment(
    body: CreateWebPaymentRequest,
    user_dao: FromDishka[UserDao],
    plan_dao: FromDishka[PlanDao],
    gateway_dao: FromDishka[PaymentGatewayDao],
    subscription_dao: FromDishka[SubscriptionDao],
    create_payment: FromDishka[CreatePayment],
    event_publisher: FromDishka[EventPublisher],
    config: FromDishka[AppConfig],
    get_available_plans: FromDishka[GetAvailablePlans],
    match_plan: FromDishka[MatchPlan],
    pricing_service: FromDishka[PricingService],
) -> CreateWebPaymentResponse:
    user = await user_dao.get_by_telegram_id(body.telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    plan = await plan_dao.get_by_id(body.plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")

    duration = plan.get_duration(body.duration_days)
    if not duration:
        raise HTTPException(status_code=404, detail=f"Duration {body.duration_days} days not found for this plan")

    try:
        gateway_type = PaymentGatewayType(body.gateway_type.upper())
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Unknown gateway type: {body.gateway_type}")

    gateway = await gateway_dao.get_by_type(gateway_type)
    if not gateway or not gateway.is_active:
        raise HTTPException(status_code=400, detail=f"Gateway '{body.gateway_type}' is not active")

    # Подарок не меняет подписку плательщика, поэтому и тип покупки у него
    # всегда NEW: CHANGE/RENEW описывали бы то, чего не происходит.
    subscription = await subscription_dao.get_current_by_telegram_id(body.telegram_id)
    kept_devices = 0
    if body.is_gift:
        purchase_type = PurchaseType.NEW
    elif subscription is None:
        purchase_type = PurchaseType.NEW
    elif subscription.plan_snapshot and subscription.plan_snapshot.id != plan.id:
        purchase_type = PurchaseType.CHANGE
        # Текущий тариф больше не продаётся — выбор нового тарифа это
        # продление, а не смена: «смена» отсчитывает срок заново и сожгла
        # бы остаток. Устройства сверх нового тарифа сохраняются докупкой,
        # если человек не отказался.
        plans = await get_available_plans.system(user)
        if await _plan_no_longer_sold(subscription, plans, match_plan):
            purchase_type = PurchaseType.RENEW
            if body.keep_devices:
                kept_devices = devices_to_keep(subscription.device_limit, plan.device_limit)
    else:
        purchase_type = PurchaseType.RENEW

    surcharge = (
        pricing_service.device_surcharge(plan, kept_devices, duration.days, gateway.currency)
        if kept_devices
        else Decimal(0)
    )
    base_price = duration.get_price(gateway.currency) + surcharge
    discount = getattr(user, "personal_discount", 0) or 0
    final_amount = base_price * (100 - discount) / Decimal(100)

    pricing = PriceDetailsDto(
        original_amount=base_price,
        discount_percent=discount,
        final_amount=final_amount.quantize(Decimal("0.01")),
    )

    plan_snapshot = PlanSnapshotDto.from_plan(plan, body.duration_days)
    if kept_devices:
        # Едут в снимке оплаты: продление выставит их счётчиком у подписки.
        plan_snapshot = replace(plan_snapshot, extra_devices=kept_devices)

    # Отмечаем, что покупка пришла из кабинета: в логе иначе не отличить её
    # от покупки в боте, а доли этих двух путей нам нужны.
    logger.info(
        f"{user.log} Web payment requested: plan '{plan.name}', "
        f"{body.duration_days} day(s), '{gateway_type}', gift={body.is_gift}, "
        f"type={purchase_type}, kept_devices={kept_devices}"
    )

    try:
        result = await create_payment(
            user,
            CreatePaymentDto(
                plan_snapshot=plan_snapshot,
                pricing=pricing,
                purchase_type=purchase_type,
                gateway_type=gateway_type,
                return_url=body.return_url,
                is_gift=body.is_gift,
                source="web",
            ),
        )
    except Exception as e:
        await _report_payment_failure(
            e,
            what="Web payment creation",
            user=user,
            event_publisher=event_publisher,
            config=config,
        )
        raise HTTPException(status_code=502, detail=f"Payment creation failed: {e}")

    return CreateWebPaymentResponse(
        payment_id=str(result.id),
        payment_url=result.url,
    )


# ---------------------------------------------------------------------------
# Promocodes
# ---------------------------------------------------------------------------


class ActivatePromocodeRequest(BaseModel):
    code: str


class ActivatePromocodeResponse(BaseModel):
    code: str
    reward_type: str
    reward: str


@router.post(
    "/promocodes/{telegram_id}/activate",
    response_model=ActivatePromocodeResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def activate_promocode(
    telegram_id: int,
    body: ActivatePromocodeRequest,
    user_dao: FromDishka[UserDao],
    activate: FromDishka[ActivatePromocode],
) -> ActivatePromocodeResponse:
    """
    Активация промокода бота из веб-кабинета.

    Коды заводятся в панели бота и должны действовать в обоих местах: свой
    список кодов на сайте означал бы две несвязанные системы и коды, которые
    работают где-то одном.
    """
    user = await user_dao.get_by_telegram_id(telegram_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    try:
        promo = await activate.system(ActivatePromocodeDto(code=body.code.strip(), user=user))
    except PromocodeError as e:
        # Отказ по промокоду — не сбой сервиса, а нормальный исход. Раньше
        # ловился только ValueError, а бот бросает свои исключения, поэтому
        # наружу уходила 500 и пользователь видел «не удалось активировать»
        # вместо настоящей причины.
        reasons = {
            PromocodeNotFoundError: "Промокод не найден",
            PromocodeExpiredError: "Срок действия промокода истёк",
            PromocodeAlreadyActivatedError: "Вы уже активировали этот промокод",
            PromocodeNotAvailableError: "Промокод недоступен",
        }
        # Порядок важен: PromocodeExpiredError наследует NotAvailable, и при
        # проверке по базовому классу истёкший код получил бы общий текст.
        detail = next(
            (msg for cls, msg in reasons.items() if isinstance(e, cls)),
            str(e) or "Промокод не может быть активирован",
        )
        raise HTTPException(status_code=400, detail=detail)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return ActivatePromocodeResponse(
        code=promo.code,
        reward_type=promo.reward_type.value.lower(),
        reward=str(promo.reward),
    )



# ---------------------------------------------------------------------------
# Подарочные подписки
# ---------------------------------------------------------------------------


class GiftCodeResponse(BaseModel):
    code: str
    plan_name: str
    duration_days: int
    expires_at: datetime


@router.get(
    "/gifts/{payment_id}",
    response_model=GiftCodeResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def get_gift_code(
    payment_id: UUID,
    transaction_dao: FromDishka[TransactionDao],
    promocode_dao: FromDishka[PromocodeDao],
) -> GiftCodeResponse:
    """
    Код, выпущенный по оплаченному подарку.

    Сайт спрашивает эту ручку после возврата с оплаты: своего канала событий
    у него нет, а до подтверждения платежа кода ещё не существует.
    """
    transaction = await transaction_dao.get_by_payment_id(payment_id)
    if not transaction or not transaction.is_gift:
        raise HTTPException(status_code=404, detail="Gift payment not found")
    if transaction.status != TransactionStatus.COMPLETED:
        raise HTTPException(status_code=409, detail="Payment is not completed yet")

    promo = await promocode_dao.get_by_code(gift_code_for_payment(payment_id))
    if not promo:
        raise HTTPException(status_code=404, detail="Gift code not issued")

    return GiftCodeResponse(
        code=promo.code,
        plan_name=transaction.plan_snapshot.name,
        duration_days=transaction.plan_snapshot.duration,
        expires_at=promo.expires_at,
    )


class PromocodeInfoResponse(BaseModel):
    code: str
    reward_type: str
    plan_name: str | None = None
    duration_days: int | None = None
    expires_at: datetime | None = None
    is_used: bool


@router.get(
    "/promocodes/{code}",
    response_model=PromocodeInfoResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def get_promocode_info(
    code: str,
    promocode_dao: FromDishka[PromocodeDao],
) -> PromocodeInfoResponse:
    """
    Что внутри кода — для страницы получателя до входа в аккаунт.

    Активацию не выполняет: показывает содержимое, чтобы человек видел, что
    ему подарили, ещё до регистрации.
    """
    promo = await promocode_dao.get_by_code(code.strip().upper())
    if not promo or not promo.is_active:
        raise HTTPException(status_code=404, detail="Промокод не найден")

    used = 0
    if promo.id is not None:
        used = await promocode_dao.get_activations_count(promo.id)

    snapshot = promo.plan_snapshot or {}
    return PromocodeInfoResponse(
        code=promo.code,
        reward_type=promo.reward_type.value.lower(),
        plan_name=snapshot.get("name"),
        duration_days=snapshot.get("duration"),
        expires_at=promo.expires_at,
        is_used=bool(promo.max_activations and used >= promo.max_activations),
    )


class AdLinkStatsItem(BaseModel):
    """Итог по одной рекламной ссылке."""

    code: str
    name: str
    is_active: bool
    clicks_count: int
    unique_clicks: int
    paid_count: int
    # Деньгами в этом файле везде отдаётся float — держим один формат,
    # чтобы читающей стороне не пришлось разбирать два разных.
    revenue_rub: float
    conversion_pct: float
    # Чья кампания. Без этого поля сводку нельзя разложить по партнёрам,
    # не опрашивая '/links/{code}' по одной ссылке.
    owner_telegram_id: int | None = None


# Объявлено выше '/links/{code}': FastAPI разбирает роуты по порядку, и при
# обратном порядке 'stats' уехало бы в тот обработчик как код ссылки.
@router.get(
    "/links/stats",
    response_model=list[AdLinkStatsItem],
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def links_stats(
    ad_link_dao: FromDishka[AdLinkDao],
    user_dao: FromDishka[UserDao],
) -> list[AdLinkStatsItem]:
    """
    Клики, оплаты и выручка по каждой рекламной ссылке.

    То же, что показывает админка бота, но машинно: внешний инструмент
    сверяет это со своими размещениями и считает окупаемость закупки.
    Отдаётся накопленный итог — динамику считает тот, кто спрашивает,
    по разнице между снимками.

    Внутренний id ссылки наружу не отдаём: снаружи её опознают по коду,
    а ключ таблицы бота знать никому не нужно.
    """
    rows = await ad_link_dao.get_all_links_comparison()

    # Сводка приходит без владельца, а телеграмный id живёт у пользователя,
    # не у ссылки. Собираем разом: ссылок десятки, и запрос на каждую в
    # цикле дал бы столько же обращений к базе на один вызов ручки.
    links = {link.code: link.owner_user_id for link in await ad_link_dao.get_all()}
    owner_ids = {value for value in links.values() if value is not None}
    telegram_by_user: dict[int, int] = {}
    for user_id in owner_ids:
        owner = await user_dao.get_by_id(user_id)
        if owner is not None:
            telegram_by_user[user_id] = owner.telegram_id

    return [
        AdLinkStatsItem(
            code=row.code,
            name=row.name,
            is_active=row.is_active,
            clicks_count=row.clicks_count,
            unique_clicks=row.unique_clicks,
            paid_count=row.paid_count,
            revenue_rub=float(row.revenue_rub),
            conversion_pct=row.conversion_pct,
            owner_telegram_id=telegram_by_user.get(links.get(row.code)),  # type: ignore[arg-type]
        )
        for row in rows
    ]


class CreateAdLinkRequest(BaseModel):
    """Заявка на рекламную ссылку от внешнего инструмента."""

    code: str
    name: str
    # Чья это ссылка. Без владельца карточка в боте показывает «без партнёра»,
    # и с оплат по ней никому не начисляется — для размещения, которое ведёт
    # партнёр, это неверно.
    owner_telegram_id: int | None = None


class CreateAdLinkResponse(BaseModel):
    code: str
    name: str
    owner_telegram_id: int | None = None
    # Оба адреса, а не выбор одного: какой нужен, решает размещение, а не
    # момент создания ссылки. telegram_url оставлен прежним, чтобы уже
    # написанные вызовы получали ровно то же, что получали.
    deeplink_url: str = ""
    # Как выглядит ссылка, решает бот: есть адрес сайта — ведём на посадочную,
    # нет — на deep link. Отдаём готовой, чтобы снаружи это правило не повторяли.
    telegram_url: str


@router.post(
    "/links",
    response_model=CreateAdLinkResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def create_ad_link(
    body: CreateAdLinkRequest,
    response: Response,
    ad_link_dao: FromDishka[AdLinkDao],
    bot_service: FromDishka[BotService],
    partner_dao: FromDishka[PartnerDao],
    user_dao: FromDishka[UserDao],
    uow: FromDishka[UnitOfWork],
) -> CreateAdLinkResponse:
    """
    Завести рекламную ссылку снаружи.

    До сих пор ссылку можно было создать только руками в админке бота, и
    внешний инструмент упирался в это: метку он придумывал, а бот о ней не
    знал — переход по такой ссылке не привязывался ни к чему.

    Повтор запроса с тем же кодом безопасен: занятый код отдаётся как есть,
    со статусом 200 вместо 201. Так обрыв связи не превращается в ошибку, а
    чужой код видно по имени в ответе.
    """
    code = body.code.strip()
    name = body.name.strip()

    if not AD_LINK_CODE_PATTERN.match(code):
        raise HTTPException(
            status_code=422,
            detail="Код: латинские буквы и цифры, до 61 символа",
        )
    if not name:
        raise HTTPException(status_code=422, detail="Название не может быть пустым")

    # Владельцем может быть только заведённый партнёр: иначе ссылка
    # закрепилась бы за тем, кому начислять некуда, и это вскрылось бы
    # только при первой оплате.
    owner_user_id: int | None = None
    if body.owner_telegram_id is not None:
        owner = await user_dao.get_by_telegram_id(body.owner_telegram_id)
        partner = (
            await partner_dao.get_by_user_id(owner.id)
            if owner is not None and owner.id is not None
            else None
        )
        if partner is None:
            raise HTTPException(
                status_code=422,
                detail="Владелец не найден среди партнёров",
            )
        owner_user_id = owner.id

    existing = await ad_link_dao.get_by_code(code)
    if existing is not None:
        # Отдаём настоящего владельца, а не присланного: код мог быть занят
        # чужой ссылкой, и эхо запроса выглядело бы как подтверждение.
        existing_owner = None
        if existing.owner_user_id is not None:
            owner_user = await user_dao.get_by_id(existing.owner_user_id)
            existing_owner = owner_user.telegram_id if owner_user else None
        response.status_code = 200
        return CreateAdLinkResponse(
            code=existing.code,
            name=existing.name,
            owner_telegram_id=existing_owner,
            telegram_url=await bot_service.get_ad_link_url(existing.code),
            deeplink_url=await bot_service.get_ad_deeplink_url(existing.code),
        )

    async with uow:
        link = await ad_link_dao.create(name=name, code=code)
        if owner_user_id is not None and link.id is not None:
            await ad_link_dao.set_owner(link.id, owner_user_id)
        await uow.commit()

    logger.info(f"[AdLink] Created link '{code}' via internal API")
    response.status_code = 201
    return CreateAdLinkResponse(
        code=link.code,
        name=link.name,
        owner_telegram_id=body.owner_telegram_id if owner_user_id else None,
        telegram_url=await bot_service.get_ad_link_url(link.code),
        deeplink_url=await bot_service.get_ad_deeplink_url(link.code),
    )


class LinkLookupResponse(BaseModel):
    """Что стоит за кодом из рекламной или реферальной ссылки."""

    kind: str  # "ad" | "referral"
    code: str
    is_active: bool
    title: str | None = None
    telegram_url: str
    # Что человек получит за переход. Поля у ссылки были с самого начала,
    # но посадочная их не показывала — механика была настроена и молчала.
    bonus_days: int = 0
    bonus_discount_pct: int = 0
    # Разовая скидка: сгорает после первой оплаты. Постоянная выше остаётся
    # у человека навсегда, поэтому в закупе обычно ставят эту.
    bonus_discount_once_pct: int = 0


@router.get(
    "/links/{code}",
    response_model=LinkLookupResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def lookup_link(
    code: str,
    ad_link_dao: FromDishka[AdLinkDao],
    user_dao: FromDishka[UserDao],
    bot_service: FromDishka[BotService],
) -> LinkLookupResponse:
    """
    Разбор кода для посадочной страницы сайта.

    Реклама идёт не только внутри Telegram, и у нового человека его может
    не быть: ссылка ведёт на сайт, а сайт спрашивает здесь, что за код ему
    принесли. Коды остаются в базе бота — один источник правды.

    Ссылка на бота отдаётся готовой, чтобы сайту не пришлось повторять у
    себя правила сборки deep link.
    """
    ad_link = await ad_link_dao.get_by_code(code)
    if ad_link is not None:
        return LinkLookupResponse(
            kind="ad",
            code=code,
            is_active=ad_link.is_active,
            title=ad_link.name,
            # Deep link, а не посадочная. Эту ручку спрашивает сама
            # посадочная, чтобы узнать, куда вести человека дальше, и
            # получала в ответ собственный адрес: кнопка «Продолжить в
            # Telegram» перезагружала ту же страницу, в бота человек не
            # попадал, код до него не доезжал, привязки к ссылке и партнёру
            # не было. Молча: в отчёте это выглядело как переходы без оплат.
            telegram_url=await bot_service.get_ad_deeplink_url(code),
            bonus_days=ad_link.bonus_days,
            bonus_discount_pct=ad_link.bonus_discount_pct,
            bonus_discount_once_pct=ad_link.bonus_discount_once_pct,
        )

    referrer = await user_dao.get_by_referral_code(code)
    if referrer is not None:
        # Имя пригласившего наружу не отдаём: ссылку открывает посторонний
        # человек, и знать, кто его позвал, ему незачем.
        return LinkLookupResponse(
            kind="referral",
            code=code,
            is_active=True,
            title=None,
            # То же самое, что и у рекламной ветки выше: устроена одинаково.
            telegram_url=await bot_service.get_referral_deeplink_url(code),
        )

    raise HTTPException(status_code=404, detail="Link not found")


@router.post(
    "/links/{code}/visit",
    status_code=204,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def register_link_visit(
    code: str,
    ad_link_dao: FromDishka[AdLinkDao],
    uow: FromDishka[UnitOfWork],
) -> None:
    """
    Переход по ссылке засчитан на посадочной сайта.

    Человека здесь ещё нет — только визит, поэтому растёт лишь счётчик
    переходов. Привязка к пользователю происходит позже, при регистрации,
    когда появляется, к чему привязывать.
    """
    link = await ad_link_dao.get_by_code(code)
    if link is None or not link.is_active:
        return
    async with uow:
        await ad_link_dao.increment_clicks(link.id)
        await uow.commit()


class PartnerListItem(BaseModel):
    """Строка списка партнёров для внешнего инструмента."""

    telegram_id: int
    name: str
    username: str | None = None
    is_active: bool
    rate_pct: float


@router.get(
    "/partners",
    response_model=list[PartnerListItem],
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def list_partners(
    partner_dao: FromDishka[PartnerDao],
    user_dao: FromDishka[UserDao],
) -> list[PartnerListItem]:
    """
    Кто у нас партнёры.

    Нужен там, где снаружи выбирают человека: при заведении ссылки через
    'POST /links' владелец задаётся телеграмным id, и брать его было
    неоткуда — приходилось спрашивать у владельца бота руками.

    Отдаём условия и состояние, но не реквизиты выплат и не суммы: список
    нужен для выбора, а деньги партнёра лежат в его собственной сводке.
    """
    items: list[PartnerListItem] = []
    for partner in await partner_dao.get_all():
        user = await user_dao.get_by_id(partner.user_id)
        if user is None:
            continue
        items.append(
            PartnerListItem(
                telegram_id=user.telegram_id,
                name=user.name or f"#{partner.user_id}",
                username=user.username,
                is_active=partner.is_active,
                rate_pct=float(partner.rate_pct),
            )
        )
    return items


class PartnerOverviewResponse(BaseModel):
    """
    Сводка для кабинета партнёра.

    Ни имён, ни telegram id приглашённых: партнёр видит числа и деньги, но
    не людей. Это и позиция по данным пользователей, и защита от того,
    чтобы базу можно было увести вместе с уходом партнёра.
    """

    rate_pct: float
    hold_days: int
    min_payout: float
    is_active: bool
    payout_details: str
    payout_requested: bool
    max_bonus_days: int
    #
    pending: float
    available: float
    paid: float
    total: float
    payments_count: int
    #
    clicks: int
    signups: int
    links: list[dict]
    # Дневной ряд за месяц: без него партнёр видит только итог и не понимает,
    # растёт он или затухает.
    daily: list[dict]
    # История: без неё «начислено 4200 ₽» — число без объяснения, и первый
    # же вопрос партнёра будет «откуда».
    earnings: list[dict]
    payouts: list[dict]


@router.get(
    "/partners/{telegram_id}/overview",
    response_model=PartnerOverviewResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def partner_overview(
    telegram_id: int,
    user_dao: FromDishka[UserDao],
    partner_dao: FromDishka[PartnerDao],
    ad_link_dao: FromDishka[AdLinkDao],
) -> PartnerOverviewResponse:
    user = await user_dao.get_by_telegram_id(telegram_id)
    if user is None or user.id is None:
        raise HTTPException(status_code=404, detail="User not found")

    partner = await partner_dao.get_by_user_id(user.id)
    if partner is None:
        raise HTTPException(status_code=404, detail="Not a partner")

    balance = await partner_dao.get_balance(partner.id)

    # Воронка собирается по ссылкам партнёра. Считаем по тем же данным, что
    # видит владелец в разделе рекламы, чтобы цифры у обеих сторон сходились.
    own_links = [ln for ln in await ad_link_dao.get_all() if ln.owner_user_id == user.id]

    # Общий календарь на месяц: дни без переходов должны оставаться в ряду,
    # иначе график сглаживает провалы и врёт.
    since = datetime.now(timezone.utc) - timedelta(days=29)
    calendar = [(since + timedelta(days=i)).date().isoformat() for i in range(30)]
    links: list[dict] = []
    clicks = signups = 0
    for ln in own_links:
        stats = await ad_link_dao.get_stats(ln.id)
        clicks += ln.clicks_count
        signups += stats.unique_clicks
        # Ряд по каждой ссылке отдельно: без него партнёр видит общую сумму
        # и не может сравнить размещения между собой, а ради этого их и
        # заводят по одной на площадку.
        daily_link = await ad_link_dao.get_daily_clicks(ln.id, since)
        by_day = {d.day.isoformat(): d.unique_clicks for d in daily_link}
        links.append(
            {
                "code": ln.code,
                "name": ln.name,
                "is_active": ln.is_active,
                "clicks": ln.clicks_count,
                "signups": stats.unique_clicks,
                "trials": stats.trial_count,
                "paid": stats.paid_count,
                "bonus_days": ln.bonus_days,
                "daily": [
                    {"day": day, "clicks": by_day.get(day, 0)}
                    for day in calendar
                ],
            }
        )

    return PartnerOverviewResponse(
        rate_pct=float(partner.rate_pct),
        hold_days=partner.hold_days,
        min_payout=float(partner.min_payout),
        is_active=partner.is_active,
        payout_details=partner.payout_details or "",
        payout_requested=partner.payout_requested_at is not None,
        max_bonus_days=partner.max_bonus_days,
        pending=float(balance.pending),
        available=float(balance.available),
        paid=float(balance.paid),
        total=float(balance.total),
        payments_count=balance.payments_count,
        clicks=clicks,
        signups=signups,
        links=links,
        daily=await partner_dao.get_daily(partner.id, user.id),
        earnings=[
            {
                "amount": float(e.amount),
                "rate_pct": float(e.rate_pct),
                "payment_amount": float(e.payment_amount),
                "status": e.status,
                "created_at": e.created_at.isoformat(),
                "available_at": e.available_at.isoformat(),
            }
            for e in await partner_dao.get_earnings(partner.id, limit=50)
        ],
        payouts=[
            {
                "id": p.id,
                "amount": float(p.amount),
                "created_at": p.created_at.isoformat(),
                "note": p.note,
                "confirmed": p.confirmed_at is not None,
            }
            for p in await partner_dao.get_payouts(partner.id, limit=20)
        ],
    )


class CreatePartnerLinkRequest(BaseModel):
    name: str


class CreatePartnerLinkResponse(BaseModel):
    code: str


@router.post(
    "/partners/{telegram_id}/links",
    response_model=CreatePartnerLinkResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def create_partner_link(
    telegram_id: int,
    body: CreatePartnerLinkRequest,
    create_link: FromDishka[CreatePartnerLink],
) -> CreatePartnerLinkResponse:
    """
    Партнёр заводит себе ссылку из кабинета на сайте.

    Кто именно партнёр, решается внутри по telegram_id: снаружи прийти
    может только сайт с внутренним ключом, но полагаться на это одно было
    бы неосторожно.
    """
    code = await create_link.system(
        CreatePartnerLinkDto(telegram_id=telegram_id, name=body.name)
    )
    if code is None:
        raise HTTPException(status_code=404, detail="Not a partner")
    return CreatePartnerLinkResponse(code=code)


class PayoutDetailsRequest(BaseModel):
    details: str


@router.put(
    "/partners/{telegram_id}/payout-details",
    status_code=204,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def save_payout_details(
    telegram_id: int,
    body: PayoutDetailsRequest,
    save_details: FromDishka[SavePayoutDetails],
) -> None:
    ok = await save_details.system(
        SavePayoutDetailsDto(telegram_id=telegram_id, details=body.details)
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Not a partner")


class PayoutRequestResponse(BaseModel):
    amount: float


@router.post(
    "/partners/{telegram_id}/payout-request",
    response_model=PayoutRequestResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def request_payout(
    telegram_id: int,
    request_payout_uc: FromDishka[RequestPayout],
) -> PayoutRequestResponse:
    """
    Запрос выплаты от партнёра.

    409 — платить нечего, сумма ниже порога либо запрос уже висит. Отличать
    эти случаи снаружи незачем: партнёру во всех трёх нужно одно и то же —
    подождать.
    """
    amount = await request_payout_uc.system(RequestPayoutDto(telegram_id=telegram_id))
    if amount is None:
        raise HTTPException(status_code=409, detail="Payout is not available yet")
    return PayoutRequestResponse(amount=float(amount))


class LinkBonusRequest(BaseModel):
    bonus_days: int


class LinkBonusResponse(BaseModel):
    bonus_days: int


@router.put(
    "/partners/{telegram_id}/links/{code}/bonus",
    response_model=LinkBonusResponse,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def set_link_bonus(
    telegram_id: int,
    code: str,
    body: LinkBonusRequest,
    set_bonus: FromDishka[SetLinkBonus],
) -> LinkBonusResponse:
    applied = await set_bonus.system(
        SetLinkBonusDto(telegram_id=telegram_id, code=code, bonus_days=body.bonus_days)
    )
    if applied is None:
        raise HTTPException(status_code=404, detail="Link not found or not yours")
    return LinkBonusResponse(bonus_days=applied)


@router.post(
    "/partners/{telegram_id}/payouts/{payout_id}/confirm",
    status_code=204,
    dependencies=[Depends(verify_internal_key)],
)
@inject
async def confirm_payout(
    telegram_id: int,
    payout_id: int,
    confirm: FromDishka[ConfirmPayout],
) -> None:
    ok = await confirm.system(
        ConfirmPayoutDto(telegram_id=telegram_id, payout_id=payout_id)
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Payout not found or already confirmed")
