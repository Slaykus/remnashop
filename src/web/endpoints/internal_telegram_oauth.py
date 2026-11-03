"""
Пересылка запросов кабинета к oauth.telegram.org.

Сервер кабинета стоит в России, и соединения с Telegram с него рвутся через
раз — вход через Telegram срывался (03.11.2026). Бот стоит за границей и
с Telegram связан стабильно, а кабинет и так ходит к нему по внутреннему API.

Это не открытый прокси: адреса Telegram зашиты, кабинет передаёт только
параметры обмена кода. Проверка подписи токена остаётся в кабинете — бот
ответ не толкует, только возвращает как есть.
"""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel

from src.core.constants import API_V1

from .internal import verify_internal_key

router = APIRouter(
    prefix=API_V1 + "/internal/telegram-oauth",
    tags=["internal-telegram-oauth"],
    dependencies=[Depends(verify_internal_key)],
)

TOKEN_URL = "https://oauth.telegram.org/token"
JWKS_URL = "https://oauth.telegram.org/.well-known/jwks.json"


class TokenExchangeRequest(BaseModel):
    client_id: str
    client_secret: str
    code: str
    code_verifier: str
    redirect_uri: str


@router.post("/token")
async def exchange_code(body: TokenExchangeRequest) -> dict[str, Any]:
    """Обмен кода на id_token. Ответ Telegram — как есть, со статусом."""
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                TOKEN_URL,
                auth=(body.client_id, body.client_secret),
                data={
                    "grant_type": "authorization_code",
                    "code": body.code,
                    "redirect_uri": body.redirect_uri,
                    "code_verifier": body.code_verifier,
                },
            )
        return {"status": resp.status_code, "body": resp.json()}
    except (httpx.HTTPError, ValueError) as e:
        logger.warning(f"Telegram OAuth token request failed: {e!r}")
        raise HTTPException(status_code=502, detail="Telegram не ответил")


@router.get("/jwks")
async def jwks() -> dict[str, Any]:
    """Открытые ключи подписи Telegram."""
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(JWKS_URL)
        resp.raise_for_status()
        return resp.json()
    except (httpx.HTTPError, ValueError) as e:
        logger.warning(f"Telegram JWKS request failed: {e!r}")
        raise HTTPException(status_code=502, detail="Telegram не ответил")
