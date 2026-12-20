"""Admin management of the whitelist-bypass (WL) traffic quota.

The fork exposed this through bot admin dialogs; upstream's admin is the native web
dashboard, so the same operations live here as admin API endpoints.
"""

from typing import Optional

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.dependencies.admin import require_admin
from app.api.errors import error_responses
from app.core.actor import Actor
from app.core.utils.time import datetime_now
from app.modules.node_quota.config import load_node_quota_config
from app.modules.node_quota.repository import NodeQuotaRepository

router = APIRouter(prefix="/admin/node-quota", tags=["node-quota"])


class NodeQuotaRow(BaseModel):
    user_id: int
    used_gb: float
    limit_gb: float
    is_restricted: bool
    period_start: Optional[str] = None


class NodeQuotaListResponse(BaseModel):
    enabled: bool
    items: list[NodeQuotaRow]


_GB = 1024**3


def _row(row, limit: float) -> NodeQuotaRow:
    return NodeQuotaRow(
        user_id=row.user_id,
        used_gb=round(row.used_bytes / _GB, 2),
        limit_gb=limit,
        is_restricted=bool(row.is_restricted),
        period_start=row.period_start.isoformat() if row.period_start else None,
    )


@router.get("", response_model=NodeQuotaListResponse)
@inject
async def list_node_quota(
    repository: FromDishka[NodeQuotaRepository],
    actor: Actor = Depends(require_admin),
) -> NodeQuotaListResponse:
    cfg = load_node_quota_config()
    rows = await repository.get_all()
    return NodeQuotaListResponse(
        enabled=cfg.enabled, items=[_row(r, cfg.monthly_limit_gb) for r in rows]
    )


@router.post("/{user_id:int}/actions/reset-usage", response_model=NodeQuotaRow)
@inject
async def reset_usage(
    user_id: int,
    repository: FromDishka[NodeQuotaRepository],
    actor: Actor = Depends(require_admin),
) -> NodeQuotaRow:
    cfg = load_node_quota_config()
    await repository.upsert(
        user_id, used_bytes=0, reset_baseline_bytes=0, period_start=datetime_now()
    )
    row = await repository.get_by_user(user_id)
    return _row(row, cfg.monthly_limit_gb)


@router.post("/{user_id:int}/actions/lift-restriction", response_model=NodeQuotaRow)
@inject
async def lift_restriction(
    user_id: int,
    repository: FromDishka[NodeQuotaRepository],
    actor: Actor = Depends(require_admin),
) -> NodeQuotaRow:
    cfg = load_node_quota_config()
    await repository.upsert(user_id, is_restricted=False, restricted_at=None)
    row = await repository.get_by_user(user_id)
    return _row(row, cfg.monthly_limit_gb)