from typing import Optional

from loguru import logger

from app.core.db.uow import UnitOfWork
from app.core.enums import TransactionStatus
from app.core.usecase import UseCase
from app.modules.partners.dto import (
    AccruePartnerEarningDto,
    CancelPartnerEarningDto,
    PartnerEarningDto,
)
from app.modules.partners.repository import PartnerRepository
from app.modules.transactions.repository import TransactionRepository


class AccruePartnerEarningUseCase(UseCase[AccruePartnerEarningDto, Optional[PartnerEarningDto]]):
    def __init__(
        self,
        partner_repository: PartnerRepository,
        transaction_repository: TransactionRepository,
        uow: UnitOfWork,
    ) -> None:
        self._partner_repository = partner_repository
        self._transaction_repository = transaction_repository
        self._uow = uow

    async def _execute(
        self, actor, data: AccruePartnerEarningDto
    ) -> Optional[PartnerEarningDto]:
        async with self._uow:
            order = await self._transaction_repository.find_by_idempotency_key(data.payment_key)
            if order is None or order.is_test or order.status is not TransactionStatus.PAID:
                return None
            earning = await self._partner_repository.accrue_for_payment(
                order.id, data.user_id, order.final_price
            )
        if earning is not None:
            logger.info(
                f"[Partner] Accrued {earning.amount} to partner {earning.partner_id} "
                f"for transaction {earning.transaction_id}"
            )
        return earning


class CancelPartnerEarningUseCase(UseCase[CancelPartnerEarningDto, int]):
    def __init__(
        self,
        partner_repository: PartnerRepository,
        transaction_repository: TransactionRepository,
        uow: UnitOfWork,
    ) -> None:
        self._partner_repository = partner_repository
        self._transaction_repository = transaction_repository
        self._uow = uow

    async def _execute(self, actor, data: CancelPartnerEarningDto) -> int:
        async with self._uow:
            order = await self._transaction_repository.find_by_idempotency_key(data.payment_key)
            if order is None:
                return 0
            return await self._partner_repository.cancel_for_transaction(order.id)


class MarkPartnerEarningsAvailableUseCase(UseCase[None, int]):
    def __init__(self, partner_repository: PartnerRepository, uow: UnitOfWork) -> None:
        self._partner_repository = partner_repository
        self._uow = uow

    async def _execute(self, actor, data: None) -> int:
        async with self._uow:
            count = await self._partner_repository.mark_available()
        if count:
            logger.info(f"[Partner] {count} earnings became available for payout")
        return count
