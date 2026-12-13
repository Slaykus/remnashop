from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Depends

from app.api.dependencies.admin import require_admin
from app.api.errors import error_responses
from app.core.actor import Actor
from app.modules.partners.api.schemas import (
    CreatePartnerRequest,
    CreatePayoutRequest,
    PartnerListResponse,
    PartnerOverviewResponse,
    PartnerPayoutResponse,
    PartnerResponse,
    UpdatePartnerRequest,
)
from app.modules.partners.dto import (
    CreatePartnerDto,
    CreatePayoutDto,
    GetPartnerOverviewDto,
    ListPartnersDto,
    RequestPayoutDto,
    UpdatePartnerDto,
)
from app.modules.partners.usecases import (
    CreatePartnerUseCase,
    CreatePayoutUseCase,
    GetPartnerOverviewUseCase,
    ListPartnersUseCase,
    RequestPayoutUseCase,
    UpdatePartnerUseCase,
)

router = APIRouter(prefix="/partners", tags=["partners"])


@router.get("", response_model=PartnerListResponse)
@inject
async def list_partners(
    use_case: FromDishka[ListPartnersUseCase],
    actor: Actor = Depends(require_admin),
) -> PartnerListResponse:
    partners = await use_case(actor, ListPartnersDto())
    return PartnerListResponse(
        partners=[PartnerResponse.model_validate(p, from_attributes=True) for p in partners]
    )


@router.post("", response_model=PartnerResponse, status_code=201, responses=error_responses(409))
@inject
async def create_partner(
    payload: CreatePartnerRequest,
    use_case: FromDishka[CreatePartnerUseCase],
    actor: Actor = Depends(require_admin),
) -> PartnerResponse:
    created = await use_case(
        actor,
        CreatePartnerDto(
            user_id=payload.user_id,
            rate_pct=payload.rate_pct,
            hold_days=payload.hold_days,
            min_payout=payload.min_payout,
            max_bonus_days=payload.max_bonus_days,
            payout_details=payload.payout_details,
            note=payload.note,
        ),
    )
    return PartnerResponse.model_validate(created, from_attributes=True)


@router.get(
    "/{partner_id:int}", response_model=PartnerOverviewResponse, responses=error_responses(404)
)
@inject
async def get_partner_overview(
    partner_id: int,
    use_case: FromDishka[GetPartnerOverviewUseCase],
    actor: Actor = Depends(require_admin),
) -> PartnerOverviewResponse:
    overview = await use_case(actor, GetPartnerOverviewDto(partner_id=partner_id))
    return PartnerOverviewResponse.model_validate(overview, from_attributes=True)


@router.patch(
    "/{partner_id:int}", response_model=PartnerResponse, responses=error_responses(404)
)
@inject
async def update_partner(
    partner_id: int,
    payload: UpdatePartnerRequest,
    use_case: FromDishka[UpdatePartnerUseCase],
    actor: Actor = Depends(require_admin),
) -> PartnerResponse:
    updated = await use_case(
        actor,
        UpdatePartnerDto(
            partner_id=partner_id,
            rate_pct=payload.rate_pct,
            hold_days=payload.hold_days,
            min_payout=payload.min_payout,
            max_bonus_days=payload.max_bonus_days,
            is_active=payload.is_active,
            payout_details=payload.payout_details,
            note=payload.note,
        ),
    )
    return PartnerResponse.model_validate(updated, from_attributes=True)


@router.post(
    "/{partner_id:int}/payout-request",
    response_model=PartnerResponse,
    responses=error_responses(400, 404),
)
@inject
async def request_payout(
    partner_id: int,
    use_case: FromDishka[RequestPayoutUseCase],
    actor: Actor = Depends(require_admin),
) -> PartnerResponse:
    updated = await use_case(actor, RequestPayoutDto(partner_id=partner_id))
    return PartnerResponse.model_validate(updated, from_attributes=True)


@router.post(
    "/{partner_id:int}/payouts",
    response_model=PartnerPayoutResponse,
    status_code=201,
    responses=error_responses(400, 404),
)
@inject
async def create_payout(
    partner_id: int,
    payload: CreatePayoutRequest,
    use_case: FromDishka[CreatePayoutUseCase],
    actor: Actor = Depends(require_admin),
) -> PartnerPayoutResponse:
    payout = await use_case(
        actor, CreatePayoutDto(partner_id=partner_id, amount=payload.amount, note=payload.note)
    )
    return PartnerPayoutResponse.model_validate(payout, from_attributes=True)
