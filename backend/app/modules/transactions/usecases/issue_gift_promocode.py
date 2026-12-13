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
from app.core.enums import PromocodeAvailability, PromocodeRewardType, TransactionStatus
from app.core.exceptions import ConflictError
from app.core.usecase import UseCase
from app.core.utils.time import datetime_now
from app.modules.promocodes.dto import CreatePromocodeDto
from app.modules.promocodes.usecases.create_promocode import CreatePromocodeUseCase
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
        create_promocode_use_case: CreatePromocodeUseCase,
        uow: UnitOfWork,
    ) -> None:
        self._transaction_repository = transaction_repository
        self._create_promocode = create_promocode_use_case
        self._uow = uow

    async def _execute(self, actor: Actor, data: str) -> Optional[TransactionDto]:
        async with self._uow:
            order = await self._transaction_repository.find_by_idempotency_key(data)
        if order is None or not order.is_gift or order.status is not TransactionStatus.PAID:
            return None
        code = gift_code_for_order(order.idempotency_key)
        try:
            await self._create_promocode.system(
                CreatePromocodeDto(
                    code=code,
                    reward_type=PromocodeRewardType.SUBSCRIPTION,
                    reward_plan_id=order.plan_snapshot.plan_id,
                    reward_duration_days=order.plan_snapshot.duration_days,
                    availability=PromocodeAvailability.ALL,
                    expires_at=datetime_now() + timedelta(days=GIFT_CODE_TTL_DAYS),
                    max_activations=1,
                    is_reusable=False,
                )
            )
        except ConflictError:
            logger.info(f"Gift promocode '{code}' already issued for order '{order.id}'")
        async with self._uow:
            await self._transaction_repository.mark_fulfilled(order.id, None)
        logger.info(f"Issued gift promocode '{code}' for paid order '{order.id}'")
        return order


class GiftIssuerAdapter:
    """Binds the transactions-side gift usecase to the subscriptions GiftIssuer port."""

    def __init__(self, use_case: IssueGiftPromocodeUseCase) -> None:
        self._use_case = use_case

    async def issue(self, idempotency_key: str) -> None:
        await self._use_case.system(idempotency_key)
