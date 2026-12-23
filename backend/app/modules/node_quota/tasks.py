"""Fork node-traffic quota enforcement (hourly check, monthly reset, manual restore).

Warn at 80%, restrict at 100% by removing the monitored squad; circuit breaker
aborts if too many users would be restricted. Dry-run by default.
"""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from dishka.integrations.taskiq import FromDishka, inject
from loguru import logger
from redis.asyncio import Redis
from remnapy import RemnawaveSDK
from remnapy.models import GetNodesUsageRequestDto, UpdateUserRequestDto

from app.core.broker import broker
from app.core.db.uow import UnitOfWork
from app.core.enums import SubscriptionStatus
from app.core.utils.lock import cron_lock
from app.core.utils.time import datetime_now
from app.modules.node_quota.config import load_node_quota_config
from app.modules.node_quota.repository import NodeQuotaRepository
from app.modules.notifications.sources import BotTokenSource
from app.modules.notifications.telegram import send_telegram_text
from app.modules.subscriptions import SubscriptionRepository
from app.modules.users import UserRepository

_GB = 1024**3


def _month_start(dt: datetime) -> datetime:
    return dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def _set_squad(sdk: RemnawaveSDK, remna_id: int, squad: UUID, *, add: bool) -> None:
    user = await sdk.users.get_user_by_id(remna_id)
    squads = list(user.active_internal_squads or [])
    if add and squad not in squads:
        squads.append(squad)
    elif not add and squad in squads:
        squads.remove(squad)
    else:
        return
    await sdk.users.update_user(
        UpdateUserRequestDto(id=remna_id, active_internal_squads=squads)
    )


async def _collect_traffic(
    sdk: RemnawaveSDK, node_uuids: list[str], start: str, end: str
) -> Optional[dict[str, int]]:
    traffic: dict[str, int] = {}
    for node in node_uuids:
        try:
            result = await sdk.bandwidthstats.get_nodes_usage(
                body=GetNodesUsageRequestDto(nodes_uuids=[UUID(node)]), start=start, end=end
            )
            for entry in result.nodes:
                for item in entry.users:
                    traffic[str(item.id)] = traffic.get(str(item.id), 0) + int(item.total_bytes)
        except Exception as error:
            logger.error(f"[NodeQuota] node {node} stats failed: {error!r}")
            return None
    return traffic


@broker.task(schedule=[{"cron": "5 * * * *"}], retry_on_error=False)
@inject(patch_module=True)
async def check_node_traffic_task(
    quota_repository: FromDishka[NodeQuotaRepository],
    subscription_repository: FromDishka[SubscriptionRepository],
    user_repository: FromDishka[UserRepository],
    sdk: FromDishka[RemnawaveSDK],
    token_source: FromDishka[BotTokenSource],
    uow: FromDishka[UnitOfWork],
    redis: FromDishka[Redis],
) -> None:
    cfg = load_node_quota_config()
    if not cfg.enabled:
        return
    async with cron_lock(redis, "node_quota_check", ttl_seconds=55 * 60) as acquired:
        if not acquired:
            return
        now = datetime_now()
        period_start = _month_start(now)
        limit_bytes = int(cfg.monthly_limit_gb * _GB)
        squad = UUID(cfg.squad_uuid)
        async with uow:
            quotas = await quota_repository.get_all()
        if any(q.period_start < period_start for q in quotas):
            await _reset_monthly(quota_repository, subscription_repository, sdk, uow, cfg)
        traffic = await _collect_traffic(
            sdk, cfg.node_uuids, period_start.date().isoformat(), now.date().isoformat()
        )
        if traffic is None:
            return
        async with uow:
            subs = [
                s
                for s in await subscription_repository.list_non_terminal()
                if s.status is SubscriptionStatus.ACTIVE and s.remnawave_user_id
            ]
        if not subs:
            return
        would = sum(
            1 for s in subs if traffic.get(str(s.remnawave_user_id), 0) > limit_bytes
        )
        if would and would / len(subs) * 100 > cfg.circuit_breaker_pct:
            logger.error(f"[NodeQuota] circuit breaker: {would}/{len(subs)} over quota, abort")
            return
        token, proxy = await token_source.get_bot_token()
        warn_at = int(limit_bytes * 0.8)
        for sub in subs:
            used = traffic.get(str(sub.remnawave_user_id), 0)
            async with uow:
                quota = await quota_repository.get_by_user(sub.user_id)
                baseline = quota.reset_baseline_bytes if quota else 0
                effective = max(0, used - baseline)
                warned = quota.warned_at if quota else None
                restricted = quota.is_restricted if quota else False
                user = await user_repository.find_by_id(sub.user_id)
                if effective >= warn_at and warned is None:
                    if not cfg.dry_run and token and user and user.telegram_id:
                        await send_telegram_text(
                            token, proxy, user.telegram_id,
                            f"Вы использовали {effective / _GB:.1f} ГБ из {cfg.monthly_limit_gb:.0f} ГБ "
                            "на выделенных нодах. При превышении лимита доступ к ним будет ограничен.",
                            html=False,
                        )
                    warned = now
                if effective > limit_bytes and not restricted:
                    if not cfg.dry_run:
                        try:
                            await _set_squad(sdk, sub.remnawave_user_id, squad, add=False)
                            restricted = True
                            if token and user and user.telegram_id:
                                await send_telegram_text(
                                    token, proxy, user.telegram_id,
                                    f"Лимит {cfg.monthly_limit_gb:.0f} ГБ на выделенных нодах исчерпан. "
                                    "Доступ к ним ограничен до конца месяца.",
                                    html=False,
                                )
                        except Exception as error:
                            logger.error(f"[NodeQuota] restrict user {sub.user_id} failed: {error!r}")
                            continue
                if not cfg.dry_run:
                    await quota_repository.upsert(
                        sub.user_id,
                        period_start=period_start,
                        used_bytes=effective,
                        reset_baseline_bytes=baseline,
                        last_checked_at=now,
                        warned_at=warned,
                        is_restricted=restricted,
                        restricted_at=now if restricted and not (quota and quota.is_restricted) else (quota.restricted_at if quota else None),
                    )
        logger.info(f"[NodeQuota] check done: active={len(subs)} over={would} dry={cfg.dry_run}")


async def _reset_monthly(quota_repository, subscription_repository, sdk, uow, cfg) -> None:
    now = datetime_now()
    period_start = _month_start(now)
    squad = UUID(cfg.squad_uuid)
    async with uow:
        quotas = await quota_repository.get_all()
    restricted = [q for q in quotas if q.is_restricted]
    keep: list[int] = []
    for quota in restricted:
        async with uow:
            subs = [
                s
                for s in await subscription_repository.list_non_terminal()
                if s.user_id == quota.user_id and s.status is SubscriptionStatus.ACTIVE
            ]
        if not subs or not subs[0].remnawave_user_id:
            continue
        if cfg.dry_run:
            continue
        try:
            await _set_squad(sdk, subs[0].remnawave_user_id, squad, add=True)
        except Exception as error:
            logger.error(f"[NodeQuota] restore user {quota.user_id} failed: {error!r}")
            keep.append(quota.user_id)
    if cfg.dry_run:
        return
    async with uow:
        count = await quota_repository.reset_monthly(period_start, keep)
    logger.info(f"[NodeQuota] monthly reset: {count} reset, {len(keep)} kept restricted")


@broker.task(schedule=[{"cron": "0 0 1 * *"}], retry_on_error=False)
@inject(patch_module=True)
async def reset_node_monthly_task(
    quota_repository: FromDishka[NodeQuotaRepository],
    subscription_repository: FromDishka[SubscriptionRepository],
    sdk: FromDishka[RemnawaveSDK],
    uow: FromDishka[UnitOfWork],
    redis: FromDishka[Redis],
) -> None:
    cfg = load_node_quota_config()
    if not cfg.enabled:
        return
    async with cron_lock(redis, "node_quota_reset", ttl_seconds=2 * 60 * 60) as acquired:
        if acquired:
            await _reset_monthly(quota_repository, subscription_repository, sdk, uow, cfg)


@broker.task(retry_on_error=False)
@inject(patch_module=True)
async def restore_node_squad_task(
    subscription_repository: FromDishka[SubscriptionRepository],
    sdk: FromDishka[RemnawaveSDK],
    uow: FromDishka[UnitOfWork],
) -> None:
    cfg = load_node_quota_config()
    if not cfg.enabled:
        return
    squad = UUID(cfg.squad_uuid)
    async with uow:
        subs = [
            s
            for s in await subscription_repository.list_non_terminal()
            if s.status is SubscriptionStatus.ACTIVE and s.remnawave_user_id
        ]
    restored = 0
    for sub in subs:
        if cfg.dry_run:
            restored += 1
            continue
        try:
            await _set_squad(sdk, sub.remnawave_user_id, squad, add=True)
            restored += 1
        except Exception as error:
            logger.error(f"[NodeQuota] restore user {sub.user_id} failed: {error!r}")
    logger.info(f"[NodeQuota] restore done: {restored}/{len(subs)} dry={cfg.dry_run}")
