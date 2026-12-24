from typing import Final, Optional

import httpx
import os
from dishka.integrations.taskiq import FromDishka, inject
from loguru import logger
from redis.asyncio import Redis
from sqlalchemy.exc import SQLAlchemyError

from app.core.broker import broker
from app.core.enums import Currency
from app.core.exceptions import RetryableTaskError
from app.core.utils.lock import cron_lock
from app.modules.transactions.dto import (
    MarkOrderFulfilledDto,
    NotifyPaymentWaitlistDto,
    ReconcilePaidTransactionsDto,
    StarsPaymentDto,
)
from app.modules.transactions.repository import TransactionRepository
from app.modules.transactions.usecases import (
    ConfirmStarsPaymentUseCase,
    MarkOrderFulfilledUseCase,
    NotifyPaymentWaitlistUseCase,
    PruneExpiredTransactionsUseCase,
    ReconcilePaidTransactionsUseCase,
    SettleSavedChargesUseCase,
)

_RECONCILE_LOCK_TTL_S: Final[int] = 14 * 60
_PRUNE_LOCK_TTL_S: Final[int] = 9 * 60
_SAVED_CHARGES_LOCK_TTL_S: Final[int] = 10 * 60


@broker.task(schedule=[{"cron": "*/10 * * * *"}])
@inject(patch_module=True)
async def prune_expired_transactions_task(
    use_case: FromDishka[PruneExpiredTransactionsUseCase],
    redis: FromDishka[Redis],
) -> None:
    # each expired order asks its gateway, so a slow provider can outlast a tick
    async with cron_lock(
        redis, "prune_expired_transactions", ttl_seconds=_PRUNE_LOCK_TTL_S
    ) as acquired:
        if not acquired:
            logger.debug("prune_expired_transactions_task already running, skipping this tick")
            return
        await use_case.system()


@broker.task(schedule=[{"cron": "*/15 * * * *"}])
@inject(patch_module=True)
async def reconcile_paid_transactions_task(
    use_case: FromDishka[ReconcilePaidTransactionsUseCase],
    redis: FromDishka[Redis],
) -> None:
    async with cron_lock(
        redis, "reconcile_paid_transactions", ttl_seconds=_RECONCILE_LOCK_TTL_S
    ) as acquired:
        if not acquired:
            logger.debug("reconcile_paid_transactions_task already running, skipping this tick")
            return
        await use_case.system(ReconcilePaidTransactionsDto())


@broker.task(schedule=[{"cron": "*/1 * * * *"}])
@inject(patch_module=True)
async def settle_saved_charges_task(
    use_case: FromDishka[SettleSavedChargesUseCase],
    redis: FromDishka[Redis],
) -> None:
    async with cron_lock(
        redis, "settle_saved_charges", ttl_seconds=_SAVED_CHARGES_LOCK_TTL_S
    ) as acquired:
        if not acquired:
            logger.debug("settle_saved_charges_task already running, skipping this tick")
            return
        await use_case.system()


@broker.task(retry_on_error=True, max_retries=3)
@inject(patch_module=True)
async def mark_order_fulfilled_task(
    payment_key: str,
    subscription_id: int,
    use_case: FromDishka[MarkOrderFulfilledUseCase],
    added_days: Optional[int] = None,
) -> None:
    await use_case.system(
        MarkOrderFulfilledDto(
            payment_key=payment_key, subscription_id=subscription_id, added_days=added_days
        )
    )


@broker.task
@inject(patch_module=True)
async def notify_payment_waitlist_task(
    outbox_id: int, use_case: FromDishka[NotifyPaymentWaitlistUseCase]
) -> None:
    await use_case.system(NotifyPaymentWaitlistDto(outbox_id=outbox_id))


@broker.task(retry_on_error=True, max_retries=3)
@inject(patch_module=True)
async def confirm_stars_payment_task(
    telegram_id: int,
    payload: str,
    currency: str,
    total_amount: int,
    charge_id: str,
    use_case: FromDishka[ConfirmStarsPaymentUseCase],
) -> None:
    try:
        await use_case.system(
            StarsPaymentDto(
                telegram_id=telegram_id,
                payload=payload,
                currency=currency,
                total_amount=total_amount,
                charge_id=charge_id,
            )
        )
    except (SQLAlchemyError, OSError) as error:
        # the transaction rolled back and the PAID transition is conditional,
        # so a repeat settles the order at most once
        raise RetryableTaskError(f"Stars payment '{charge_id}' not settled yet") from error


@broker.task(retry_on_error=True, max_retries=3)
@inject(patch_module=True)
async def create_moy_nalog_receipt_task(
    payment_key: str,
    transaction_repository: FromDishka[TransactionRepository],
) -> None:
    """Fork tax bridge: queue a receipt in the external moy-nalog service (RUB paid only)."""
    url = os.environ.get("MOY_NALOG_SERVICE_URL", "").strip()
    key = os.environ.get("MOY_NALOG_SERVICE_KEY", "").strip()
    if not url or not key:
        return
    order = await transaction_repository.find_by_idempotency_key(payment_key)
    if order is None or order.is_test or order.currency is not Currency.RUB:
        return
    if order.final_price <= 0 or order.plan_snapshot.is_trial:
        return
    description = f"Подписка Rain — {order.plan_snapshot.name}"
    operation_time = (order.paid_at or order.created_at).isoformat()
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{url}/receipt",
                json={
                    "payment_id": order.idempotency_key,
                    "amount": float(order.final_price),
                    "description": description,
                    "operation_time": operation_time,
                },
                headers={"X-Service-Key": key},
            )
        logger.info(
            f"Moy Nalog receipt queued for '{payment_key}': HTTP {resp.status_code}"
        )
    except Exception as error:
        # non-critical: the receipt service keeps its own retry queue
        logger.error(f"Failed to reach Moy Nalog service for '{payment_key}': {error!r}")
