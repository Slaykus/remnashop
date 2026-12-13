from loguru import logger

from app.core.actor import Actor
from app.core.db.uow import UnitOfWork
from app.core.error_codes import ErrorCode
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.security.permissions import Permission
from app.core.usecase import UseCase
from app.modules.partners.dto import (
    CreatePartnerDto,
    CreatePayoutDto,
    PartnerDto,
    PartnerPayoutDto,
    RequestPayoutDto,
    UpdatePartnerDto,
)
from app.modules.partners.repository import PartnerRepository


class CreatePartnerUseCase(UseCase[CreatePartnerDto, PartnerDto]):
    required_permission = Permission.PARTNERS_CREATE

    def __init__(self, partner_repository: PartnerRepository, uow: UnitOfWork) -> None:
        self._partner_repository = partner_repository
        self._uow = uow

    async def _execute(self, actor: Actor, data: CreatePartnerDto) -> PartnerDto:
        async with self._uow:
            if await self._partner_repository.get_by_user_id(data.user_id) is not None:
                raise ConflictError(
                    "User is already a partner", code=ErrorCode.PARTNER_ALREADY_EXISTS
                )
            created = await self._partner_repository.create(data)
        logger.info(f"{actor.log} Created partner {created.id} for user {data.user_id}")
        return created


class UpdatePartnerUseCase(UseCase[UpdatePartnerDto, PartnerDto]):
    required_permission = Permission.PARTNERS_UPDATE

    def __init__(self, partner_repository: PartnerRepository, uow: UnitOfWork) -> None:
        self._partner_repository = partner_repository
        self._uow = uow

    async def _execute(self, actor: Actor, data: UpdatePartnerDto) -> PartnerDto:
        async with self._uow:
            updated = await self._partner_repository.update(data.partner_id, data)
        if updated is None:
            raise NotFoundError("Partner not found", code=ErrorCode.PARTNER_NOT_FOUND)
        logger.info(f"{actor.log} Updated partner {data.partner_id}")
        return updated


class RequestPayoutUseCase(UseCase[RequestPayoutDto, PartnerDto]):
    required_permission = Permission.PARTNERS_PAYOUT_MANAGE

    def __init__(self, partner_repository: PartnerRepository, uow: UnitOfWork) -> None:
        self._partner_repository = partner_repository
        self._uow = uow

    async def _execute(self, actor: Actor, data: RequestPayoutDto) -> PartnerDto:
        async with self._uow:
            partner = await self._partner_repository.get_by_id(data.partner_id)
            if partner is None:
                raise NotFoundError("Partner not found", code=ErrorCode.PARTNER_NOT_FOUND)
            balance = await self._partner_repository.get_balance(data.partner_id)
            if balance.available < partner.min_payout:
                raise ValidationError(
                    "Available balance below the minimum payout",
                    code=ErrorCode.PARTNER_PAYOUT_BELOW_MIN,
                )
            await self._partner_repository.request_payout(data.partner_id)
            updated = await self._partner_repository.get_by_id(data.partner_id)
        logger.info(f"{actor.log} Partner {data.partner_id} requested a payout")
        return updated


class CreatePayoutUseCase(UseCase[CreatePayoutDto, PartnerPayoutDto]):
    required_permission = Permission.PARTNERS_PAYOUT_MANAGE

    def __init__(self, partner_repository: PartnerRepository, uow: UnitOfWork) -> None:
        self._partner_repository = partner_repository
        self._uow = uow

    async def _execute(self, actor: Actor, data: CreatePayoutDto) -> PartnerPayoutDto:
        if data.amount <= 0:
            raise ValidationError(
                "Payout amount must be positive", code=ErrorCode.PARTNER_PAYOUT_INVALID
            )
        async with self._uow:
            partner = await self._partner_repository.get_by_id(data.partner_id)
            if partner is None:
                raise NotFoundError("Partner not found", code=ErrorCode.PARTNER_NOT_FOUND)
            balance = await self._partner_repository.get_balance(data.partner_id)
            if data.amount > balance.available:
                raise ValidationError(
                    "Payout exceeds the available balance", code=ErrorCode.PARTNER_PAYOUT_EXCEEDS
                )
            payout = await self._partner_repository.create_payout(
                data.partner_id, data.amount, data.note, actor.id if not actor.is_system else None
            )
        logger.info(f"{actor.log} Paid out {data.amount} to partner {data.partner_id}")
        return payout
