from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.dependencies.public import get_cabinet_customer
from app.api.errors import error_responses
from app.modules.gifts.usecases.gifts import (
    ClaimGiftUseCase,
    CreateGiftDto,
    CreateGiftUseCase,
    GetGiftCodeUseCase,
)
from app.modules.users import UserDto

router = APIRouter(prefix="/gifts", tags=["gifts"])


class CreateGiftRequest(BaseModel):
    plan_id: int
    duration_days: int = Field(ge=0)
    gateway_type: str
    message: str | None = Field(default=None, max_length=1000)


class GiftCreatedResponse(BaseModel):
    token: str
    payment_url: str | None


class GiftCodeResponse(BaseModel):
    code: str


class GiftClaimedResponse(BaseModel):
    plan_label: str
    message: str | None


@router.post("", response_model=GiftCreatedResponse, status_code=201)
@inject
async def create_gift(
    payload: CreateGiftRequest,
    use_case: FromDishka[CreateGiftUseCase],
    actor: UserDto = Depends(get_cabinet_customer),
) -> GiftCreatedResponse:
    result = await use_case(
        actor,
        CreateGiftDto(
            plan_id=payload.plan_id,
            duration_days=payload.duration_days,
            gateway_type=payload.gateway_type,
            message=payload.message,
        ),
    )
    return GiftCreatedResponse(token=result.token, payment_url=result.payment_url)


@router.get("/{token}/code", response_model=GiftCodeResponse, responses=error_responses(403, 404))
@inject
async def get_gift_code(
    token: str,
    use_case: FromDishka[GetGiftCodeUseCase],
    actor: UserDto = Depends(get_cabinet_customer),
) -> GiftCodeResponse:
    return GiftCodeResponse(code=await use_case(actor, token))


@router.post(
    "/{token}/claim", response_model=GiftClaimedResponse, responses=error_responses(400, 404)
)
@inject
async def claim_gift(
    token: str,
    use_case: FromDishka[ClaimGiftUseCase],
    actor: UserDto = Depends(get_cabinet_customer),
) -> GiftClaimedResponse:
    result = await use_case(actor, token)
    return GiftClaimedResponse(plan_label=result.plan_label, message=result.message)
