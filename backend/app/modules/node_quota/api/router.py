"""Whitelist-bypass (WL) traffic quota for the cabinet and the subscription page.

Only the bypass node is metered; all other nodes are unlimited. The cabinet shows its own
quota; the subscription page resolves it by the subscription's public short code.
"""

from typing import Optional

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.dependencies.public import get_cabinet_user
from app.api.errors import error_responses
from app.core.error_codes import ErrorCode
from app.core.exceptions import NotFoundError
from app.modules.node_quota.config import load_node_quota_config
from app.modules.node_quota.repository import NodeQuotaRepository
from app.modules.subscriptions.repository import SubscriptionRepository
from app.modules.users import UserDto

router = APIRouter(tags=["node-quota"])

_GB = 1024**3


class WLQuotaResponse(BaseModel):
    enabled: bool
    limit_gb: float
    used_gb: float
    remaining_gb: float
    is_restricted: bool
    period_start: Optional[str] = None


async def _quota(repo: NodeQuotaRepository, user_id: int) -> WLQuotaResponse:
    cfg = load_node_quota_config()
    row = await repo.get_by_user(user_id)
    used_gb = (row.used_bytes / _GB) if row is not None else 0.0
    limit = cfg.monthly_limit_gb
    return WLQuotaResponse(
        enabled=cfg.enabled,
        limit_gb=limit,
        used_gb=round(used_gb, 2),
        remaining_gb=round(max(0.0, limit - used_gb), 2),
        is_restricted=bool(row.is_restricted) if row is not None else False,
        period_start=row.period_start.isoformat() if row is not None else None,
    )


@router.get("/shop/wl-quota", response_model=WLQuotaResponse)
@inject
async def own_wl_quota(
    repo: FromDishka[NodeQuotaRepository],
    actor: UserDto = Depends(get_cabinet_user),
) -> WLQuotaResponse:
    return await _quota(repo, actor.id)


@router.get(
    "/subscriptions/{short_uuid}/wl-quota",
    response_model=WLQuotaResponse,
    responses=error_responses(404),
)
@inject
async def subscription_wl_quota(
    short_uuid: str,
    repo: FromDishka[NodeQuotaRepository],
    subscriptions: FromDishka[SubscriptionRepository],
) -> WLQuotaResponse:
    sub = await subscriptions.get_by_short_uuid(short_uuid)
    if sub is None:
        raise NotFoundError("Subscription not found", code=ErrorCode.SUBSCRIPTION_NOT_FOUND)
    return await _quota(repo, sub.user_id)