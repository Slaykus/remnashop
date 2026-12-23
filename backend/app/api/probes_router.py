import asyncio
from typing import Final, Optional

import httpx
from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Query, status
from fastapi.responses import JSONResponse
from loguru import logger
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.db.uow import UnitOfWork
from app.modules.settings import SettingsRepository

router = APIRouter(include_in_schema=False)

_READYZ_TIMEOUT_S: Final[float] = 2.0


async def _probe_database(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def _probe_redis(redis: Redis) -> None:
    await redis.ping()  # type: ignore[misc]


async def _is_ready(engine: AsyncEngine, redis: Redis) -> bool:
    try:
        async with asyncio.timeout(_READYZ_TIMEOUT_S):
            await _probe_database(engine)
            await _probe_redis(redis)
    except Exception:
        logger.warning("Readiness probe failed")
        return False
    return True


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
@inject
async def readyz(engine: FromDishka[AsyncEngine], redis: FromDishka[Redis]) -> JSONResponse:
    if await _is_ready(engine, redis):
        return JSONResponse(content={"status": "ready"})
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content={"status": "not ready"}
    )


async def _probe_bot(settings: SettingsRepository, uow: UnitOfWork) -> str:
    # the monitoring contract: a live bot token that Telegram accepts
    async with uow:
        bot = await settings.get_bot_settings()
    if bot.token is None:
        return "error"
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(
                f"https://api.telegram.org/bot{bot.token.get_secret_value()}/getMe"
            )
        return "ok" if resp.status_code == 200 and resp.json().get("ok") else "error"
    except Exception:
        return "error"


@router.get("/api/health")
@inject
async def api_health(
    engine: FromDishka[AsyncEngine],
    redis: FromDishka[Redis],
    settings: FromDishka[SettingsRepository],
    uow: FromDishka[UnitOfWork],
    probe: Optional[str] = Query(default=None),
) -> JSONResponse:
    """Legacy monitoring contract: {"db","redis","bot","status"}; ?probe=bot focuses the bot."""
    db = "ok"
    redis_state = "ok"
    try:
        await _probe_database(engine)
    except Exception:
        db = "error"
    try:
        await _probe_redis(redis)
    except Exception:
        redis_state = "error"
    bot = await _probe_bot(settings, uow)
    ok = db == "ok" and redis_state == "ok" and bot == "ok"
    return JSONResponse(
        content={"db": db, "redis": redis_state, "bot": bot, "status": "ok" if ok else "error"},
        status_code=status.HTTP_200_OK if ok else status.HTTP_503_SERVICE_UNAVAILABLE,
    )
