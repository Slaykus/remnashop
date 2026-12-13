from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter
from pydantic import BaseModel

from app.api.errors import error_responses
from app.modules.gifts.usecases.gifts import GetGiftUseCase

router = APIRouter(prefix="/gifts", tags=["gifts"])


class GiftInfoResponse(BaseModel):
    token: str
    plan_label: str
    plan_days: int
    message: str | None
    created_by_username: str
    expires_at: str
    paid: bool
    claimed: bool


@router.get("/{token}", response_model=GiftInfoResponse, responses=error_responses(404))
@inject
async def get_gift(token: str, use_case: FromDishka[GetGiftUseCase]) -> GiftInfoResponse:
    info = await use_case.system(token)
    return GiftInfoResponse(
        token=info.token,
        plan_label=info.plan_label,
        plan_days=info.plan_days,
        message=info.message,
        created_by_username=info.created_by_username,
        expires_at=info.expires_at,
        paid=info.paid,
        claimed=info.claimed,
    )
