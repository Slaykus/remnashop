import hashlib
import html
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Final, Optional
from uuid import UUID

from adaptix import Retort
from loguru import logger

from src.application.common import (
    EventPublisher,
    Interactor,
    Notifier,
    Redirect,
    TranslatorHub,
)
from src.application.common.dao import (
    PartnerDao,
    PaymentGatewayDao,
    PromocodeDao,
    ReferralDao,
    SubscriptionDao,
    TransactionDao,
    UserDao,
)
from src.application.common.policy import Permission
from src.application.common.uow import UnitOfWork
from src.application.dto import (
    MessagePayloadDto,
    PaymentResultDto,
    PlanSnapshotDto,
    PriceDetailsDto,
    TransactionDto,
    UserDto,
)
from src.application.dto.payment_gateway import (
    CryptomusGatewaySettingsDto,
    CryptoPayGatewaySettingsDto,
    FreeKassaGatewaySettingsDto,
    HeleketGatewaySettingsDto,
    MulenPayGatewaySettingsDto,
    PayMasterGatewaySettingsDto,
    PaymentGatewayDto,
    PlategaGatewaySettingsDto,
    RoboKassaGatewaySettingsDto,
    TelegramStarsGatewaySettingsDto,
    UrlPayGatewaySettingsDto,
    ValutixGatewaySettingsDto,
    WataGatewaySettingsDto,
    YooKassaGatewaySettingsDto,
    YooMoneyGatewaySettingsDto,
)
from src.application.events import ErrorEvent, UserPurchaseEvent
from src.application.use_cases.gateways.queries.providers import GetPaymentGatewayInstance
from src.application.use_cases.promocode.commands.manage import (
    CreatePromocode,
    CreatePromocodeDto,
)
from src.application.use_cases.referral.commands.milestone import (
    CheckReferralMilestone,
    CheckReferralMilestoneDto,
)
from src.application.use_cases.referral.commands.rewards import (
    AssignReferralRewards,
    AssignReferralRewardsDto,
)
from src.application.use_cases.subscription.commands.purchase import (
    PurchaseSubscription,
    PurchaseSubscriptionDto,
)
from src.core.config import AppConfig
from src.core.enums import (
    Currency,
    PaymentGatewayType,
    PromocodeAvailability,
    PromocodeRewardType,
    PurchaseType,
    Role,
    SystemNotificationType,
    TransactionStatus,
)
from src.core.exceptions import PurchaseError
from src.core.utils.i18n_helpers import (
    i18n_format_days,
    i18n_format_device_limit,
    i18n_format_traffic_limit,
)


class CreateDefaultPaymentGateway(Interactor[None, None]):
    required_permission = None

    def __init__(self, uow: UnitOfWork, gateway_dao: PaymentGatewayDao) -> None:
        self.uow = uow
        self.gateway_dao = gateway_dao

    async def _execute(self, actor: UserDto, data: None) -> None:
        async with self.uow:
            created_any = False

            for gateway_type in PaymentGatewayType:
                if await self.gateway_dao.get_by_type(gateway_type):
                    continue

                created_any = True

                is_active = gateway_type == PaymentGatewayType.TELEGRAM_STARS

                settings_map = {
                    PaymentGatewayType.TELEGRAM_STARS: TelegramStarsGatewaySettingsDto,
                    PaymentGatewayType.YOOKASSA: YooKassaGatewaySettingsDto,
                    PaymentGatewayType.YOOMONEY: YooMoneyGatewaySettingsDto,
                    PaymentGatewayType.CRYPTOMUS: CryptomusGatewaySettingsDto,
                    PaymentGatewayType.HELEKET: HeleketGatewaySettingsDto,
                    PaymentGatewayType.CRYPTOPAY: CryptoPayGatewaySettingsDto,
                    PaymentGatewayType.FREEKASSA: FreeKassaGatewaySettingsDto,
                    PaymentGatewayType.MULENPAY: MulenPayGatewaySettingsDto,
                    PaymentGatewayType.PAYMASTER: PayMasterGatewaySettingsDto,
                    PaymentGatewayType.PLATEGA: PlategaGatewaySettingsDto,
                    PaymentGatewayType.ROBOKASSA: RoboKassaGatewaySettingsDto,
                    PaymentGatewayType.URLPAY: UrlPayGatewaySettingsDto,
                    PaymentGatewayType.VALUTIX: ValutixGatewaySettingsDto,
                    PaymentGatewayType.WATA: WataGatewaySettingsDto,
                }
                dto_class = settings_map.get(gateway_type)
                settings = dto_class() if dto_class else None

                await self.gateway_dao.create(
                    PaymentGatewayDto(
                        type=gateway_type,
                        currency=Currency.from_gateway_type(gateway_type),
                        is_active=is_active,
                        settings=settings,
                    )
                )
                logger.info(f"Payment gateway '{gateway_type}' created")

            if created_any:
                await self._reorder_to_enum()

            await self.uow.commit()

    async def _reorder_to_enum(self) -> None:
        order = {gateway_type: i for i, gateway_type in enumerate(PaymentGatewayType, start=1)}

        for gateway in await self.gateway_dao.get_all():
            desired_index = order[gateway.type]
            if gateway.order_index != desired_index:
                gateway.order_index = desired_index
                await self.gateway_dao.update(gateway)


# Сколько бот сам допроводит платёж, у которого не прошла выдача подписки,
# и как часто пробует. Интервал совпадает с расписанием задачи
# retry_failed_purchases_task — это проверяет тест.
PURCHASE_RETRY_WINDOW: Final = timedelta(hours=6)
PURCHASE_RETRY_EVERY_MINUTES: Final = 10

# Поддержка и владелец живут по Москве; время бота — UTC.
_MSK: Final = timezone(timedelta(hours=3))


@dataclass(frozen=True)
class CreatePaymentDto:
    plan_snapshot: PlanSnapshotDto
    pricing: PriceDetailsDto
    purchase_type: PurchaseType
    gateway_type: PaymentGatewayType
    return_url: Optional[str] = None
    is_gift: bool = False
    # Где начата оплата: 'bot' или 'web' — для разбивки в админке.
    source: Optional[str] = None


class CreatePayment(Interactor[CreatePaymentDto, PaymentResultDto]):
    required_permission = Permission.PUBLIC

    def __init__(
        self,
        uow: UnitOfWork,
        payment_gateway_dao: PaymentGatewayDao,
        transaction_dao: TransactionDao,
        get_payment_gateway_instance: GetPaymentGatewayInstance,
        translator_hub: TranslatorHub,
    ) -> None:
        self.uow = uow
        self.payment_gateway_dao = payment_gateway_dao
        self.transaction_dao = transaction_dao
        self.get_payment_gateway_instance = get_payment_gateway_instance
        self.translator_hub = translator_hub

    async def _execute(self, actor: UserDto, data: CreatePaymentDto) -> PaymentResultDto:
        gateway_instance = await self.get_payment_gateway_instance.system(data.gateway_type)
        i18n = self.translator_hub.get_translator_by_locale(actor.language)

        key, kw = i18n_format_days(data.plan_snapshot.duration)
        details = i18n.get(
            "payment-invoice-description",
            purchase_type=data.purchase_type,
            name=i18n.get(data.plan_snapshot.name),
            duration=i18n.get(key, **kw),
        )

        if data.pricing.is_free:
            async with self.uow:
                existing = await self.transaction_dao.get_recent_pending(
                    user_id=actor.id,
                    plan_id=data.plan_snapshot.id,
                    duration_days=data.plan_snapshot.duration,
                    gateway_type=gateway_instance.data.type,
                )
                if existing is not None:
                    logger.info(
                        f"Reusing pending transaction '{existing.payment_id}' "
                        f"for user '{actor.remna_name}'"
                    )
                    return PaymentResultDto(id=existing.payment_id, url=None)

                transaction = TransactionDto(
                    payment_id=uuid.uuid4(),
                    user_id=actor.id,
                    status=TransactionStatus.PENDING,
                    purchase_type=data.purchase_type,
                    gateway_type=gateway_instance.data.type,
                    pricing=data.pricing,
                    currency=gateway_instance.data.currency,
                    plan_snapshot=data.plan_snapshot,
                    is_gift=data.is_gift,
                    source=data.source,
                )
                await self.transaction_dao.create(transaction)
                await self.uow.commit()

            logger.info(
                f"Payment for user '{actor.remna_name}' not created because pricing is free"
            )
            return PaymentResultDto(id=transaction.payment_id, url=None)

        transaction = TransactionDto(
            payment_id=uuid.uuid4(),
            user_id=actor.id,
            status=TransactionStatus.PENDING,
            purchase_type=data.purchase_type,
            gateway_type=gateway_instance.data.type,
            gateway_display_name=(
                gateway_instance.data.settings.display_name
                if gateway_instance.data.settings
                else None
            ),
            pricing=data.pricing,
            currency=gateway_instance.data.currency,
            plan_snapshot=data.plan_snapshot,
            is_gift=data.is_gift,
            source=data.source,
        )

        async with self.uow:
            payment: PaymentResultDto = await gateway_instance.handle_create_payment(
                amount=data.pricing.final_amount,
                details=details,
                return_url=data.return_url,
            )

            transaction.payment_id = payment.id
            await self.transaction_dao.create(transaction)
            await self.uow.commit()

        logger.info(f"Created transaction '{payment.id}' for user {actor.log}")
        return payment


class CreateTestPayment(Interactor[PaymentGatewayType, PaymentResultDto]):
    required_permission = Permission.REMNASHOP_GATEWAYS

    def __init__(
        self,
        uow: UnitOfWork,
        payment_gateway_dao: PaymentGatewayDao,
        transaction_dao: TransactionDao,
        get_payment_gateway_instance: GetPaymentGatewayInstance,
        translator_hub: TranslatorHub,
    ) -> None:
        self.uow = uow
        self.payment_gateway_dao = payment_gateway_dao
        self.transaction_dao = transaction_dao
        self.get_payment_gateway_instance = get_payment_gateway_instance
        self.translator_hub = translator_hub

    async def _execute(self, actor: UserDto, gateway_type: PaymentGatewayType) -> PaymentResultDto:
        gateway_instance = await self.get_payment_gateway_instance.system(gateway_type)
        i18n = self.translator_hub.get_translator_by_locale(actor.language)

        test_pricing = PriceDetailsDto.test()
        test_plan_snapshot = PlanSnapshotDto.test()

        payment: PaymentResultDto = await gateway_instance.handle_create_payment(
            amount=test_pricing.final_amount,
            details=i18n.get("test-payment"),
        )

        async with self.uow:
            transaction = TransactionDto(
                payment_id=payment.id,
                user_id=actor.id,
                status=TransactionStatus.PENDING,
                is_test=True,
                purchase_type=PurchaseType.NEW,
                gateway_type=gateway_instance.data.type,
                gateway_display_name=(
                    gateway_instance.data.settings.display_name
                    if gateway_instance.data.settings
                    else None
                ),
                pricing=test_pricing,
                currency=gateway_instance.data.currency,
                plan_snapshot=test_plan_snapshot,
            )
            await self.transaction_dao.create(transaction)
            await self.uow.commit()

        logger.info(f"Created test transaction '{payment.id}' for user {actor.log}")
        return payment


def gift_code_for_payment(payment_id: UUID) -> str:
    """
    Подарочный код, выведенный из идентификатора платежа.

    Детерминированность решает две задачи сразу: повторный вебхук шлюза даёт
    тот же код и не выпускает второй подарок, а сайту не нужно отдельное
    хранилище связи «платёж — код» — он выводит его тем же способом.
    """
    digest = hashlib.sha256(f"rain-gift:{payment_id}".encode()).hexdigest()
    return f"GIFT{digest[:8].upper()}"


@dataclass(frozen=True)
class ProcessPaymentDto:
    payment_id: UUID
    new_transaction_status: TransactionStatus
    gateway_type: PaymentGatewayType


class ProcessPayment(Interactor[ProcessPaymentDto, None]):
    required_permission = None

    def __init__(
        self,
        uow: UnitOfWork,
        user_dao: UserDao,
        transaction_dao: TransactionDao,
        subscription_dao: SubscriptionDao,
        referral_dao: ReferralDao,
        event_publisher: EventPublisher,
        notifier: Notifier,
        redirect: Redirect,
        assign_referral_rewards: AssignReferralRewards,
        check_referral_milestone: CheckReferralMilestone,
        purchase_subscription: PurchaseSubscription,
        create_promocode: CreatePromocode,
        promocode_dao: PromocodeDao,
        partner_dao: PartnerDao,
        retort: Retort,
        config: AppConfig,
    ) -> None:
        self.uow = uow
        self.user_dao = user_dao
        self.transaction_dao = transaction_dao
        self.subscription_dao = subscription_dao
        self.referral_dao = referral_dao
        self.event_publisher = event_publisher
        self.notifier = notifier
        self.redirect = redirect
        self.assign_referral_rewards = assign_referral_rewards
        self.check_referral_milestone = check_referral_milestone
        self.purchase_subscription = purchase_subscription
        self.create_promocode = create_promocode
        self.promocode_dao = promocode_dao
        self.partner_dao = partner_dao
        self.retort = retort
        self.config = config

    async def _execute(self, actor: UserDto, data: ProcessPaymentDto) -> None:
        payment_id = data.payment_id
        new_status = data.new_transaction_status

        async with self.uow:
            transaction = await self.transaction_dao.get_by_payment_id(payment_id)

            if not transaction:
                logger.critical(f"Transaction not found for '{payment_id}'")
                return

            if transaction.gateway_type != data.gateway_type:
                logger.error(
                    f"Gateway mismatch for transaction '{payment_id}': "
                    f"expected '{transaction.gateway_type}', got '{data.gateway_type}'"
                )
                return

            user = await self.user_dao.get_by_id(transaction.user_id)

            if not user:
                logger.critical(f"User not found for transaction '{payment_id}'")
                return

            if new_status == TransactionStatus.CANCELED:
                updated = await self.transaction_dao.transition_status(
                    payment_id,
                    TransactionStatus.CANCELED,
                    (TransactionStatus.PENDING,),
                )
                if not updated:
                    logger.warning(
                        f"Cancel transition did not match for '{payment_id}', "
                        f"user '{user.remna_name}' — already transitioned"
                    )
                    return
                await self.uow.commit()
                logger.info(f"Payment canceled '{payment_id}' for user {user.log}")
                return

            elif new_status == TransactionStatus.COMPLETED:
                updated = await self.transaction_dao.transition_status(
                    payment_id,
                    TransactionStatus.COMPLETED,
                    (TransactionStatus.PENDING, TransactionStatus.FAILED),
                )
                if not updated:
                    logger.warning(
                        f"Completed transition did not match for '{payment_id}', "
                        f"user '{user.remna_name}' — already transitioned"
                    )
                    return
                await self.uow.commit()

            elif new_status == TransactionStatus.REFUNDED:
                updated = await self.transaction_dao.transition_status(
                    payment_id,
                    TransactionStatus.REFUNDED,
                    (TransactionStatus.COMPLETED,),
                )
                if not updated:
                    logger.warning(
                        f"Refund transition did not match for '{payment_id}', "
                        f"user '{user.remna_name}' — not in COMPLETED"
                    )
                    return
                await self.uow.commit()
                logger.warning(f"Payment refunded '{payment_id}' for user {user.log}")
                await self.notifier.notify_admins(
                    MessagePayloadDto(
                        i18n_key="event-payment.refunded",
                        i18n_kwargs={
                            "payment_id": str(payment_id),
                            "gateway_type": transaction.gateway_type,
                            "final_amount": transaction.pricing.final_amount,
                            "original_amount": transaction.pricing.original_amount,
                            "discount_percent": transaction.pricing.discount_percent,
                            "currency": transaction.currency.symbol,
                            "telegram_id": user.telegram_id or 0,
                            "username": user.username or 0,
                            "name": user.name,
                            "email": user.email,
                        },
                    )
                )
                # Subscription revocation is a separate task (out of scope here)
                return

            else:
                logger.warning(
                    f"Received unhandled transaction status '{new_status}' "
                    f"for payment '{payment_id}', user '{user.remna_name}'"
                )
                return

        # UoW closed cleanly; purchase_subscription will open its own UoW
        await self._handle_success(user, transaction)
        logger.info(f"Payment succeeded '{payment_id}' for user {user.log}")

    # Срок жизни подарочного кода. Не активировали — сгорает.
    GIFT_CODE_TTL_DAYS = 30

    async def _issue_gift_promocode(self, user: UserDto, transaction: TransactionDto) -> None:
        """
        Превращает оплаченный подарок в одноразовый промокод.

        Награда — SUBSCRIPTION со снимком плана, а не дни: награда в днях
        молча теряется у получателя без активной подписки, а это как раз
        типичный получатель подарка.
        """
        code = gift_code_for_payment(transaction.payment_id)
        expires_at = datetime.now(timezone.utc) + timedelta(days=self.GIFT_CODE_TTL_DAYS)

        # Вебхук шлюза может прийти повторно. Код выводится из payment_id, то
        # есть при повторе получится тот же самый — значит подарок уже выдан,
        # и второй раз выпускать нечего.
        existing = await self.promocode_dao.get_by_code(code)
        if existing is not None:
            logger.info(
                f"Gift promocode '{code}' already issued for transaction "
                f"'{transaction.payment_id}' — skipping"
            )
            return

        try:
            promo = await self.create_promocode.system(
                CreatePromocodeDto(
                    code=code,
                    reward_type=PromocodeRewardType.SUBSCRIPTION,
                    # Именно retort, а не asdict: колонка JSONB, а в снимке
                    # лежат UUID и енамы — asdict оставляет их объектами, и
                    # вставка падает на сериализации.
                    plan_snapshot=self.retort.dump(transaction.plan_snapshot),
                    availability=PromocodeAvailability.ALL,
                    expires_at=expires_at,
                    max_activations=1,
                    is_reusable=False,
                )
            )
        except Exception as e:
            # Деньги уже приняты, поэтому молчать нельзя: без кода покупатель
            # остаётся ни с чем, и разбираться придётся вручную.
            logger.critical(
                f"Gift promocode not issued for paid transaction "
                f"'{transaction.payment_id}', user {user.log}: {e}"
            )
            # Через событие, а не личным сообщением админам: события уходят в
            # супергруппу по настроенной маршрутизации, и такой сигнал там не
            # потеряется среди личной переписки.
            await self.event_publisher.publish(
                ErrorEvent(
                    **self.config.build.data,
                    telegram_id=user.telegram_id,
                    username=user.username,
                    name=user.name,
                    exception=e,
                )
            )
            return

        logger.info(
            f"Gift promocode '{promo.code}' issued for transaction "
            f"'{transaction.payment_id}' by user {user.log}"
        )
        # Подстановки передаются внутри payload: у notify_user нет отдельного
        # параметра i18n_kwargs, и вызов с ним падал уже после выпуска кода —
        # подарок выдавался, а покупатель оставался без сообщения.
        await self.notifier.notify_user(
            user,
            MessagePayloadDto(
                i18n_key="ntf-gateway.gift-issued",
                i18n_kwargs={"code": promo.code, "days": self.GIFT_CODE_TTL_DAYS},
            ),
        )

    async def _accrue_partner_share(self, user: UserDto, transaction: TransactionDto) -> None:
        """
        Записывает долю партнёра с подтверждённого платежа.

        Начисление считается один раз и дальше не пересчитывается: запрос
        задним числом «все оплаты этого человека» меняется со временем и
        способен зачесть один платёж двум партнёрам сразу. Ставка тоже
        запоминается — её повышение не должно переписывать прошлое.

        Сбой начисления не отменяет покупку: подписка человеку важнее, а
        недостающее начисление видно в журнале и восстанавливается вручную.
        """
        try:
            # id по умолчанию 0, а не None: транзакция без него не сохранена,
            # и привязывать начисление не к чему.
            if not transaction.id:
                logger.warning(
                    f"[Partner] Transaction '{transaction.payment_id}' has no id, skipping accrual"
                )
                return
            earning = await self.partner_dao.accrue_for_payment(
                transaction_id=transaction.id,
                user_id=user.id,
                payment_amount=transaction.pricing.final_amount,
            )
            if earning is None:
                return

            # Партнёру сообщаем сразу: без этого он узнаёт о заработке,
            # только если сам вспомнит открыть кабинет.
            partner = await self.partner_dao.get_by_id(earning.partner_id)
            owner = await self.user_dao.get_by_id(partner.user_id) if partner else None
            if owner is not None:
                await self.notifier.notify_user(
                    owner,
                    MessagePayloadDto(
                        i18n_key="ntf-partner.earning",
                        i18n_kwargs={
                            "amount": str(earning.amount),
                            "payment": str(earning.payment_amount),
                            "rate": str(earning.rate_pct),
                            "available": earning.available_at.strftime("%d.%m.%Y"),
                        },
                    ),
                )
        except Exception as e:
            logger.error(
                f"[Partner] Failed to accrue for transaction '{transaction.payment_id}': {e}"
            )
            await self.event_publisher.publish(
                ErrorEvent(
                    **self.config.build.data,
                    telegram_id=user.telegram_id,
                    exception=e,
                )
            )

    @staticmethod
    def _payment_alert_kwargs(user: UserDto, transaction: TransactionDto) -> dict:
        """
        Данные платежа для сообщений владельцу о сбое и восстановлении.

        Сообщения лежат в custom.ftl, а он не видит общих фрагментов базового
        набора, поэтому всё нужное передаётся готовыми значениями. Имя
        экранируем: ники вроде <$--ILYA--$> ломали разбор HTML в телеграме.
        """
        return {
            "payment_id": str(transaction.payment_id),
            "final_amount": str(transaction.pricing.final_amount),
            "currency": transaction.currency.symbol,
            "telegram_id": user.telegram_id or 0,
            "name": html.escape(user.name or "—"),
        }

    async def _sync_referral_milestones(
        self, user: UserDto, transaction: TransactionDto
    ) -> None:
        if (
            transaction.is_test
            or transaction.is_gift
            or transaction.pricing.is_free
            or transaction.purchase_type
            not in (PurchaseType.NEW, PurchaseType.RENEW, PurchaseType.CHANGE)
            or transaction.plan_snapshot.is_trial
        ):
            return

        try:
            referrers = await self.referral_dao.get_paid_direct_referrer_ids(user.id or 0)
            for referrer_id in referrers:
                await self.check_referral_milestone.system(
                    CheckReferralMilestoneDto(referrer_id=referrer_id)
                )
        except Exception:
            logger.exception(
                f"Referral milestone recalculation failed for user '{user.remna_name}' "
                f"after payment '{transaction.payment_id}'"
            )

    async def _handle_success(self, user: UserDto, transaction: TransactionDto) -> None:
        if transaction.is_test:
            await self.notifier.notify_user(user, i18n_key="ntf-gateway.test-payment-confirmed")
            return

        # Подарок: подписка не достаётся плательщику, вместо неё выпускается
        # одноразовый промокод. Ветка стоит до всей обычной логики, а обычная
        # покупка (is_gift=False) идёт дальше ровно как раньше.
        if transaction.is_gift:
            await self._issue_gift_promocode(user, transaction)
            return

        await self._accrue_partner_share(user, transaction)

        subscription = await self.subscription_dao.get_current(user.id)
        old_plan = subscription.plan_snapshot if subscription else None

        event = UserPurchaseEvent(
            user_id=user.id,
            telegram_id=user.telegram_id,
            name=user.name,
            email=user.email,
            username=user.username,
            #
            purchase_type=transaction.purchase_type,
            is_trial_plan=transaction.plan_snapshot.is_trial,
            payment_id=transaction.payment_id,
            gateway_type=transaction.gateway_type,
            final_amount=transaction.pricing.final_amount,
            discount_percent=transaction.pricing.discount_percent,
            original_amount=transaction.pricing.original_amount,
            currency=transaction.currency.symbol,
            #
            plan_name=(transaction.plan_snapshot.name, {}),
            plan_type=transaction.plan_snapshot.type,
            devices_total=transaction.plan_snapshot.device_limit,
            plan_traffic_limit=i18n_format_traffic_limit(transaction.plan_snapshot.traffic_limit),
            plan_device_limit=i18n_format_device_limit(transaction.plan_snapshot.device_limit),
            plan_duration=i18n_format_days(transaction.plan_snapshot.duration),
            #
            previous_plan_name=(old_plan.name, {}) if old_plan else "N/A",
            previous_plan_type={
                "key": "plan-type",
                "plan_type": old_plan.type if old_plan else "N/A",
            },
            previous_plan_traffic_limit=i18n_format_traffic_limit(old_plan.traffic_limit)
            if old_plan
            else "N/A",
            previous_plan_device_limit=i18n_format_device_limit(old_plan.device_limit)
            if old_plan
            else "N/A",
            previous_plan_duration=i18n_format_days(old_plan.duration) if old_plan else "N/A",
        )

        # Прошлая попытка выдать подписку по этому платежу уже упала: это
        # повтор от retry_failed_purchases_task. Переход FAILED -> COMPLETED
        # атомарен, поэтому повтор не может выдать подписку дважды.
        is_retry = transaction.status == TransactionStatus.FAILED

        try:
            await self.purchase_subscription.system(
                PurchaseSubscriptionDto(user, transaction, subscription)
            )
        except Exception as e:
            async with self.uow:  # fresh UoW, no nesting
                await self.transaction_dao.update_status(
                    transaction.payment_id, TransactionStatus.FAILED
                )
                await self.uow.commit()

            if is_retry:
                # Тихо: владелец о сбое уже знает и ждёт исхода, клиент уже
                # видел экран ошибки. Повторять то и другое каждые десять
                # минут — только шум.
                logger.warning(
                    f"Retry of purchase failed again for user '{user.remna_name}', "
                    f"transaction '{transaction.payment_id}': {e!r}"
                )
                raise PurchaseError(e)

            logger.exception(
                f"Failed to process purchase for user '{user.remna_name}', "
                f"transaction '{transaction.payment_id}'"
            )
            # Не «требуется ручная проверка», как раньше: бот сам повторит
            # выдачу, и владельцу важно знать, до какого часа ждать, — иначе
            # он вернёт деньги, а через десять минут подписка выдастся сама.
            retry_until = (transaction.created_at or datetime.now(timezone.utc)) + (
                PURCHASE_RETRY_WINDOW
            )
            await self.notifier.notify_system(
                MessagePayloadDto(
                    i18n_key="event-payment-purchase-retrying",
                    i18n_kwargs={
                        **self._payment_alert_kwargs(user, transaction),
                        "retry_every": PURCHASE_RETRY_EVERY_MINUTES,
                        "retry_until": retry_until.astimezone(_MSK).strftime("%d.%m %H:%M"),
                    },
                ),
                roles=[Role.OWNER, Role.DEV],
                notification_type=SystemNotificationType.SYSTEM,
            )
            if user.telegram_id is not None:
                await self.redirect.to_failed_payment(user.telegram_id, paid=True)
            raise PurchaseError(e)

        await self.event_publisher.publish(event)

        if is_retry:
            logger.info(
                f"Purchase recovered on retry for user '{user.remna_name}', "
                f"transaction '{transaction.payment_id}'"
            )
            await self.notifier.notify_system(
                MessagePayloadDto(
                    i18n_key="event-payment-purchase-recovered",
                    i18n_kwargs=self._payment_alert_kwargs(user, transaction),
                ),
                roles=[Role.OWNER, Role.DEV],
                notification_type=SystemNotificationType.SYSTEM,
            )

        await self._sync_referral_milestones(user, transaction)

        if not transaction.pricing.is_free:
            # The purchase is already COMPLETED and committed. Referral rewards are
            # best-effort: their failure must not break the successful purchase nor
            # leave the transaction in a non-terminal state for retry. Isolate it.
            try:
                await self.assign_referral_rewards.system(
                    AssignReferralRewardsDto(user, transaction)
                )
            except Exception:
                logger.exception(
                    f"Referral reward assignment failed for user '{user.remna_name}', "
                    f"transaction '{transaction.payment_id}' — purchase succeeded"
                )
                await self.notifier.notify_admins(
                    MessagePayloadDto(
                        i18n_key="event-payment.referral-failed",
                        i18n_kwargs={
                            "payment_id": str(transaction.payment_id),
                            "gateway_type": transaction.gateway_type,
                            "final_amount": transaction.pricing.final_amount,
                            "original_amount": transaction.pricing.original_amount,
                            "discount_percent": transaction.pricing.discount_percent,
                            "currency": transaction.currency.symbol,
                            "telegram_id": user.telegram_id or 0,
                            "username": user.username or 0,
                            "name": user.name,
                            "email": user.email,
                        },
                    )
                )

        if user.telegram_id is not None:
            await self._redirect_after_success(user.telegram_id, transaction)

    async def _redirect_after_success(self, telegram_id: int, transaction: TransactionDto) -> None:
        if transaction.purchase_type == PurchaseType.DEVICES:
            # Экран успеха подписки тут не к месту: человек покупал не
            # устройство. Возвращаем туда, где виден поднявшийся лимит.
            await self.redirect.to_devices(telegram_id)
        else:
            await self.redirect.to_success_payment(telegram_id, transaction.purchase_type)
