from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.dependencies.public import get_cabinet_customer
from app.api.errors import error_responses
from app.modules.partners.api.schemas import PartnerOverviewResponse, PartnerResponse
from app.modules.partners.usecases.own_partner import (
    GetOwnPartnerOverviewUseCase,
    RequestOwnPayoutUseCase,
    UpdateOwnPayoutDetailsUseCase,
)
from app.modules.users import UserDto

router = APIRouter(prefix="/partners/me", tags=["partners"])


class UpdatePayoutDetailsRequest(BaseModel):
    payout_details: str = Field(max_length=2000)


@router.get("", response_model=PartnerOverviewResponse, responses=error_responses(404))
@inject
async def get_own_partner_overview(
    use_case: FromDishka[GetOwnPartnerOverviewUseCase],
    actor: UserDto = Depends(get_cabinet_customer),
) -> PartnerOverviewResponse:
    overview = await use_case(actor, None)
    return PartnerOverviewResponse.model_validate(overview, from_attributes=True)


@router.post(
    "/payout-request", response_model=PartnerResponse, responses=error_responses(400, 404)
)
@inject
async def request_own_payout(
    use_case: FromDishka[RequestOwnPayoutUseCase],
    actor: UserDto = Depends(get_cabinet_customer),
) -> PartnerResponse:
    partner = await use_case(actor, None)
    return PartnerResponse.model_validate(partner, from_attributes=True)


@router.patch(
    "/payout-details", response_model=PartnerResponse, responses=error_responses(404)
)
@inject
async def update_own_payout_details(
    payload: UpdatePayoutDetailsRequest,
    use_case: FromDishka[UpdateOwnPayoutDetailsUseCase],
    actor: UserDto = Depends(get_cabinet_customer),
) -> PartnerResponse:
    partner = await use_case(actor, payload.payout_details)
    return PartnerResponse.model_validate(partner, from_attributes=True)
