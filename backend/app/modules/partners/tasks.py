from typing import Final, cast

from dishka.integrations.taskiq import FromDishka, inject
from redis.asyncio import Redis

from app.core.broker import broker
from app.core.utils.lock import cron_lock
from app.modules.partners.dto import AccruePartnerEarningDto, CancelPartnerEarningDto
from app.modules.partners.usecases import (
    AccruePartnerEarningUseCase,
    CancelPartnerEarningUseCase,
    MarkPartnerEarningsAvailableUseCase,
)

_AVAILABLE_LOCK_TTL_S: Final[int] = 4 * 60


@broker.task
@inject(patch_module=True)
async def accrue_partner_earning_task(
    use_case: FromDishka[AccruePartnerEarningUseCase],
    user_id: int,
    payment_key: str,
) -> None:
    await use_case.system(AccruePartnerEarningDto(user_id=user_id, payment_key=payment_key))


@broker.task
@inject(patch_module=True)
async def cancel_partner_earning_task(
    use_case: FromDishka[CancelPartnerEarningUseCase],
    payment_key: str,
) -> None:
    await use_case.system(CancelPartnerEarningDto(payment_key=payment_key))


@broker.task(schedule=[{"cron": "*/5 * * * *"}])
@inject(patch_module=True)
async def mark_partner_earnings_available_task(
    use_case: FromDishka[MarkPartnerEarningsAvailableUseCase],
    redis: FromDishka[Redis],
) -> None:
    async with cron_lock(redis, "partner_mark_available", ttl_seconds=_AVAILABLE_LOCK_TTL_S) as ok:
        if not ok:
            return
        await use_case.system(None)
