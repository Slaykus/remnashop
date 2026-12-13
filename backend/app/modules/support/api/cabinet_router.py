from typing import Any, Optional

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.dependencies.public import get_cabinet_customer
from app.modules.support.bridge import (
    SupportBridge,
    SupportNotConfiguredError,
    SupportUnavailableError,
)
from app.modules.users import UserDto

router = APIRouter(prefix="/support", tags=["support"])


class SendMessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


def _guard(error: Exception) -> HTTPException:
    if isinstance(error, SupportNotConfiguredError):
        return HTTPException(status_code=503, detail="Support service not configured")
    return HTTPException(status_code=502, detail=str(error))


@router.post("/message")
@inject
async def send_message(
    payload: SendMessageRequest,
    bridge: FromDishka[SupportBridge],
    actor: UserDto = Depends(get_cabinet_customer),
) -> dict[str, Any]:
    try:
        return await bridge.send_message(
            actor.id, payload.text, actor.name or actor.username or "", actor.telegram_id
        )
    except (SupportNotConfiguredError, SupportUnavailableError) as error:
        raise _guard(error)


@router.get("/messages")
@inject
async def get_messages(
    bridge: FromDishka[SupportBridge],
    since_id: int = Query(default=0, ge=0),
    actor: UserDto = Depends(get_cabinet_customer),
) -> list[dict[str, Any]]:
    try:
        return await bridge.get_messages(actor.id, since_id)
    except (SupportNotConfiguredError, SupportUnavailableError) as error:
        raise _guard(error)


@router.get("/ticket-status")
@inject
async def get_ticket_status(
    bridge: FromDishka[SupportBridge],
    actor: UserDto = Depends(get_cabinet_customer),
) -> dict[str, Any]:
    try:
        return await bridge.get_ticket_status(actor.id)
    except (SupportNotConfiguredError, SupportUnavailableError) as error:
        raise _guard(error)
