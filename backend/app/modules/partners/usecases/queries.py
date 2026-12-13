from app.core.actor import Actor
from app.core.db.uow import UnitOfWork
from app.core.error_codes import ErrorCode
from app.core.exceptions import NotFoundError
from app.core.security.permissions import Permission
from app.core.usecase import UseCase
from app.modules.partners.dto import (
    GetPartnerOverviewDto,
    ListPartnersDto,
    PartnerDto,
    PartnerOverviewDto,
)
from app.modules.partners.repository import PartnerRepository


class ListPartnersUseCase(UseCase[ListPartnersDto, list[PartnerDto]]):
    required_permission = Permission.PARTNERS_VIEW

    def __init__(self, partner_repository: PartnerRepository, uow: UnitOfWork) -> None:
        self._partner_repository = partner_repository
        self._uow = uow

    async def _execute(self, actor: Actor, data: ListPartnersDto) -> list[PartnerDto]:
        async with self._uow:
            return await self._partner_repository.get_all()


class GetPartnerOverviewUseCase(UseCase[GetPartnerOverviewDto, PartnerOverviewDto]):
    required_permission = Permission.PARTNERS_DETAIL_VIEW

    def __init__(self, partner_repository: PartnerRepository, uow: UnitOfWork) -> None:
        self._partner_repository = partner_repository
        self._uow = uow

    async def _execute(self, actor: Actor, data: GetPartnerOverviewDto) -> PartnerOverviewDto:
        async with self._uow:
            partner = await self._partner_repository.get_by_id(data.partner_id)
            if partner is None:
                raise NotFoundError("Partner not found", code=ErrorCode.PARTNER_NOT_FOUND)
            balance = await self._partner_repository.get_balance(data.partner_id)
            earnings = await self._partner_repository.get_earnings(data.partner_id)
            payouts = await self._partner_repository.get_payouts(data.partner_id)
        return PartnerOverviewDto(
            partner=partner, balance=balance, earnings=earnings, payouts=payouts
        )
