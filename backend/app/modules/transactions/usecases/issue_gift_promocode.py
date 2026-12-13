"""Turn a paid gift order into a one-time subscription promocode (fork parity).

The code is derived from the order's idempotency_key, so a redelivered webhook
yields the same code and never issues a second gift. Reward is SUBSCRIPTION with
the order's plan snapshot (days would silently vanish for a recipient with no
active subscription — the typical gift recipient).
"""

import hashlib
from datetime import timedelta
from typing import Final, Optional

from loguru import logger

from app.core.actor import Actor
from app.core.db.uow import UnitOfWork
from app.core.enums import TransactionStatus
from app.core.usecase import UseCase
from app.core.utils.time import datetime_now
from app.modules.gifts.repository import GiftRepository
from app.modules.subscriptions.ports import GiftPromocodeCreator
from app.modules.transactions.dto import TransactionDto
from app.modules.transactions.repository import TransactionRepository

GIFT_CODE_TTL_DAYS: Final[int] = 30


def gift_code_for_order(idempotency_key: str) -> str:
    digest = hashlib.sha256(f"rain-gift:{idempotency_key}".encode()).hexdigest()
    return f"GIFT{digest[:8].upper()}"


class IssueGiftPromocodeUseCase(UseCase[str, Optional[TransactionDto]]):
    required_permission = None

    def __init__(
        self,
        transaction_repository: TransactionRepository,
        gift_promocode_creator: GiftPromocodeCreator,
        gift_repository: GiftRepository,
        uow: UnitOfWork,
    ) -> None:
        self._transaction_repository = transaction_repository
        self._gift_promocode_creator = gift_promocode_creator
        self._gifts = gift_repository
        self._uow = uow

    async def _execute(self, actor: Actor, data: str) -> Optional[TransactionDto]:
        async with self._uow:
            order = await self._transaction_repository.find_by_idempotency_key(data)
        if order is None or not order.is_gift or order.status is not TransactionStatus.PAID:
            return None
        code = gift_code_for_order(order.idempotency_key)
        await self._gift_promocode_creator.create_gift(
            code,
            order.plan_snapshot.plan_id,
            order.plan_snapshot.duration_days,
            datetime_now() + timedelta(days=GIFT_CODE_TTL_DAYS),
        )
        async with self._uow:
            await self._gifts.mark_paid(order.id, code)
            await self._transaction_repository.mark_fulfilled(order.id, None)
        logger.info(f"Issued gift promocode '{code}' for paid order '{order.id}'")
        return order


class GiftIssuerAdapter:
    """Binds the transactions-side gift usecase to the subscriptions GiftIssuer port."""

    def __init__(self, use_case: IssueGiftPromocodeUseCase) -> None:
        self._use_case = use_case

    async def issue(self, idempotency_key: str) -> None:
        await self._use_case.system(idempotency_key)
