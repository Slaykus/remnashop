from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.dependencies.public import get_cabinet_user
from app.api.errors import error_responses
from app.modules.partners.api.schemas import PartnerOverviewResponse, PartnerResponse
from app.modules.partners.usecases.own_partner import (
    GetOwnPartnerOverviewUseCase,
    RequestOwnPayoutUseCase,
    UpdateOwnPayoutDetailsUseCase,
)
from app.modules.partners.usecases.own_links import (
    CreateOwnLinkDto,
    CreateOwnPartnerLinkUseCase,
    ListOwnPartnerLinksUseCase,
)
from app.modules.users import UserDto

router = APIRouter(prefix="/partners/me", tags=["partners"])


class UpdatePayoutDetailsRequest(BaseModel):
    payout_details: str = Field(max_length=2000)


class CreateLinkRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class PartnerLinkResponse(BaseModel):
    id: int
    code: str
    name: str
    is_active: bool
    signups: int
    trials: int
    paid: int


@router.get("", response_model=PartnerOverviewResponse, responses=error_responses(404))
@inject
async def get_own_partner_overview(
    use_case: FromDishka[GetOwnPartnerOverviewUseCase],
    actor: UserDto = Depends(get_cabinet_user),
) -> PartnerOverviewResponse:
    overview = await use_case(actor, None)
    return PartnerOverviewResponse.model_validate(overview, from_attributes=True)


@router.post(
    "/payout-request", response_model=PartnerResponse, responses=error_responses(400, 404)
)
@inject
async def request_own_payout(
    use_case: FromDishka[RequestOwnPayoutUseCase],
    actor: UserDto = Depends(get_cabinet_user),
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
    actor: UserDto = Depends(get_cabinet_user),
) -> PartnerResponse:
    partner = await use_case(actor, payload.payout_details)
    return PartnerResponse.model_validate(partner, from_attributes=True)


@router.get("/links", response_model=list[PartnerLinkResponse], responses=error_responses(404))
@inject
async def list_own_links(
    use_case: FromDishka[ListOwnPartnerLinksUseCase],
    actor: UserDto = Depends(get_cabinet_user),
) -> list[PartnerLinkResponse]:
    rows = await use_case(actor, None)
    return [
        PartnerLinkResponse(
            id=r.link.id,
            code=r.link.code,
            name=r.link.name,
            is_active=r.link.is_active,
            signups=r.signups,
            trials=r.trials,
            paid=r.paid,
        )
        for r in rows
    ]


@router.post("/links", response_model=PartnerLinkResponse, status_code=201, responses=error_responses(400, 404))
@inject
async def create_own_link(
    payload: CreateLinkRequest,
    use_case: FromDishka[CreateOwnPartnerLinkUseCase],
    actor: UserDto = Depends(get_cabinet_user),
) -> PartnerLinkResponse:
    link = await use_case(actor, CreateOwnLinkDto(name=payload.name))
    return PartnerLinkResponse(
        id=link.id, code=link.code, name=link.name, is_active=link.is_active, signups=0, trials=0, paid=0
    )
