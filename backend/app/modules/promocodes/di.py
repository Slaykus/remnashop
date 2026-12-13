from dishka import Provider, Scope, alias, provide, provide_all

from app.modules.plans import PlanReferenceCleaner
from app.modules.promocodes.availability import PromocodeLivenessCheck
from app.modules.promocodes.plan_references import PromocodePlanReferences
from app.modules.promocodes.repository import PromocodeRepository
from app.modules.promocodes.targets import PromocodeTargets
from app.modules.promocodes.usecases import (
    ActivatePromocodeByLinkUseCase,
    ActivatePromocodeUseCase,
    CreatePromocodeUseCase,
    DeletePromocodeUseCase,
    GeneratePromocodeCodeUseCase,
    GetPromocodeRewardUseCase,
    GetPromocodeSummaryUseCase,
    GetPromocodeUseCase,
    ListPromocodeActivatedUsersUseCase,
    ListPromocodesUseCase,
    ListPromocodeTargetsUseCase,
    ListUserPromocodeActivationsUseCase,
    UpdatePromocodeUseCase,
    ValidatePromocodeUseCase,
    WarnExpiringPromocodeDiscountsUseCase,
)
from app.modules.promocodes.usecases.gift_promocode_creator import GiftPromocodeCreatorAdapter
from app.modules.subscriptions.ports import GiftPromocodeCreator
from app.modules.transactions import PromocodeLiveness
from app.modules.users import PromocodeLiveness as UserPromocodeLiveness


class PromocodesProvider(Provider):
    scope = Scope.REQUEST

    promocode_repository = provide(PromocodeRepository)
    promocode_targets = provide(PromocodeTargets)
    promocode_liveness_check = provide(PromocodeLivenessCheck)
    promocode_liveness = alias(source=PromocodeLivenessCheck, provides=PromocodeLiveness)
    user_promocode_liveness = alias(source=PromocodeLivenessCheck, provides=UserPromocodeLiveness)
    promocode_plan_references = provide(PromocodePlanReferences)
    plan_reference_cleaner = alias(source=PromocodePlanReferences, provides=PlanReferenceCleaner)
    gift_promocode_creator_adapter = provide(GiftPromocodeCreatorAdapter)
    gift_promocode_creator = alias(
        source=GiftPromocodeCreatorAdapter, provides=GiftPromocodeCreator
    )
    use_cases = provide_all(
        CreatePromocodeUseCase,
        UpdatePromocodeUseCase,
        DeletePromocodeUseCase,
        ListPromocodesUseCase,
        GetPromocodeUseCase,
        GetPromocodeRewardUseCase,
        ListUserPromocodeActivationsUseCase,
        GeneratePromocodeCodeUseCase,
        GetPromocodeSummaryUseCase,
        ListPromocodeActivatedUsersUseCase,
        ActivatePromocodeUseCase,
        ActivatePromocodeByLinkUseCase,
        ListPromocodeTargetsUseCase,
        ValidatePromocodeUseCase,
        WarnExpiringPromocodeDiscountsUseCase,
    )


def get_promocodes_providers() -> list[Provider]:
    return [PromocodesProvider()]
