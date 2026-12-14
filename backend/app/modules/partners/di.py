from typing import cast

from dishka import Provider, Scope, provide, provide_all

from app.modules.partners.dispatch import (
    AccruePartnerEarningDispatch,
    CancelPartnerEarningDispatch,
    MarkPartnerEarningsAvailableDispatch,
)
from app.modules.partners.repository import PartnerRepository
from app.modules.partners.tasks import (
    accrue_partner_earning_task,
    cancel_partner_earning_task,
    mark_partner_earnings_available_task,
)
from app.modules.partners.usecases import (
    AccruePartnerEarningUseCase,
    CancelPartnerEarningUseCase,
    CreatePartnerUseCase,
    CreatePayoutUseCase,
    GetOwnPartnerOverviewUseCase,
    GetPartnerOverviewUseCase,
    ListPartnersUseCase,
    MarkPartnerEarningsAvailableUseCase,
    RequestOwnPayoutUseCase,
    RequestPayoutUseCase,
    UpdateOwnPayoutDetailsUseCase,
    UpdatePartnerUseCase,
    CreateOwnPartnerLinkUseCase,
    ListOwnPartnerLinksUseCase,
)


class PartnerProvider(Provider):
    scope = Scope.REQUEST

    partner_repository = provide(PartnerRepository)
    use_cases = provide_all(
        AccruePartnerEarningUseCase,
        CancelPartnerEarningUseCase,
        MarkPartnerEarningsAvailableUseCase,
        CreatePartnerUseCase,
        CreatePayoutUseCase,
        RequestPayoutUseCase,
        UpdatePartnerUseCase,
        GetPartnerOverviewUseCase,
        ListPartnersUseCase,
        GetOwnPartnerOverviewUseCase,
        RequestOwnPayoutUseCase,
        UpdateOwnPayoutDetailsUseCase,
        CreateOwnPartnerLinkUseCase,
        ListOwnPartnerLinksUseCase,
    )

    @provide(scope=Scope.APP)
    def accrue_dispatch(self) -> AccruePartnerEarningDispatch:
        return cast(AccruePartnerEarningDispatch, accrue_partner_earning_task)

    @provide(scope=Scope.APP)
    def cancel_dispatch(self) -> CancelPartnerEarningDispatch:
        return cast(CancelPartnerEarningDispatch, cancel_partner_earning_task)

    @provide(scope=Scope.APP)
    def mark_available_dispatch(self) -> MarkPartnerEarningsAvailableDispatch:
        return cast(MarkPartnerEarningsAvailableDispatch, mark_partner_earnings_available_task)


def get_partners_providers() -> list[Provider]:
    return [PartnerProvider()]
