"""Customer self-service for the partner program (cabinet sessions)."""

from loguru import logger

from app.core.actor import Actor
from app.core.db.uow import UnitOfWork
from app.core.error_codes import ErrorCode
from app.core.exceptions import NotFoundError, ValidationError
from app.core.security.permissions import Permission
from app.core.usecase import UseCase
from app.modules.partners.dto import (
    PartnerDto,
    PartnerOverviewDto,
    UpdatePartnerDto,
)
from app.modules.partners.repository import PartnerRepository


class GetOwnPartnerOverviewUseCase(UseCase[None, PartnerOverviewDto]):
    required_permission = Permission.PUBLIC

    def __init__(self, partner_repository: PartnerRepository, uow: UnitOfWork) -> None:
        self._partner_repository = partner_repository
        self._uow = uow

    async def _execute(self, actor: Actor, data: None) -> PartnerOverviewDto:
        async with self._uow:
            partner = await self._partner_repository.get_by_user_id(actor.id)
            if partner is None:
                raise NotFoundError("Not a partner", code=ErrorCode.PARTNER_NOT_FOUND)
            balance = await self._partner_repository.get_balance(partner.id)
            earnings = await self._partner_repository.get_earnings(partner.id)
            payouts = await self._partner_repository.get_payouts(partner.id)
        return PartnerOverviewDto(partner=partner, balance=balance, earnings=earnings, payouts=payouts)


class RequestOwnPayoutUseCase(UseCase[None, PartnerDto]):
    required_permission = Permission.PUBLIC

    def __init__(self, partner_repository: PartnerRepository, uow: UnitOfWork) -> None:
        self._partner_repository = partner_repository
        self._uow = uow

    async def _execute(self, actor: Actor, data: None) -> PartnerDto:
        async with self._uow:
            partner = await self._partner_repository.get_by_user_id(actor.id)
            if partner is None:
                raise NotFoundError("Not a partner", code=ErrorCode.PARTNER_NOT_FOUND)
            balance = await self._partner_repository.get_balance(partner.id)
            if balance.available < partner.min_payout:
                raise ValidationError(
                    "Available balance below the minimum payout",
                    code=ErrorCode.PARTNER_PAYOUT_BELOW_MIN,
                )
            await self._partner_repository.request_payout(partner.id)
            updated = await self._partner_repository.get_by_id(partner.id)
        logger.info(f"{actor.log} Partner {partner.id} requested a payout")
        return updated


class UpdateOwnPayoutDetailsUseCase(UseCase[str, PartnerDto]):
    required_permission = Permission.PUBLIC

    def __init__(self, partner_repository: PartnerRepository, uow: UnitOfWork) -> None:
        self._partner_repository = partner_repository
        self._uow = uow

    async def _execute(self, actor: Actor, data: str) -> PartnerDto:
        async with self._uow:
            partner = await self._partner_repository.get_by_user_id(actor.id)
            if partner is None:
                raise NotFoundError("Not a partner", code=ErrorCode.PARTNER_NOT_FOUND)
            updated = await self._partner_repository.update(
                partner.id, UpdatePartnerDto(partner_id=partner.id, payout_details=data)
            )
        logger.info(f"{actor.log} Partner {partner.id} updated payout details")
        return updated
