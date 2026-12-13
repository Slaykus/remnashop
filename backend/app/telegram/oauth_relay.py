"""RF relay: the cabinet/api process cannot reach oauth.telegram.org from Russia.

The telegram process sits abroad (or behind the bot's SOCKS proxy) and forwards
the code->token exchange verbatim. Not an open proxy: the Telegram URL is fixed
and the caller only passes exchange parameters; the shared secret gates it.
Signature/id_token interpretation stays with the caller.
"""

import os
from typing import Any, Final

import aiohttp
from aiohttp_socks import ProxyConnector
from fastapi import FastAPI, Header, HTTPException, Request
from loguru import logger
from pydantic import BaseModel

_TOKEN_URL: Final[str] = "https://oauth.telegram.org/token"
_SECRET_HEADER: Final[str] = "x-internal-relay-secret"


class TokenExchangeRequest(BaseModel):
    client_id: str
    client_secret: str
    code: str
    code_verifier: str
    redirect_uri: str


def register_oauth_relay(app: FastAPI) -> None:
    @app.post("/internal/telegram-oauth/token")
    async def exchange_code(
        body: TokenExchangeRequest,
        request: Request,
        x_internal_relay_secret: str = Header(default=""),
    ) -> dict[str, Any]:
        expected = os.environ.get("TELEGRAM_OAUTH_RELAY_SECRET", "")
        if not expected or x_internal_relay_secret != expected:
            raise HTTPException(status_code=401, detail="Invalid relay secret")
        proxy = getattr(request.app.state, "bot_proxy", None)
        connector = ProxyConnector.from_url(proxy) if proxy else None
        try:
            async with aiohttp.ClientSession(connector=connector) as session:
                async with session.post(
                    _TOKEN_URL,
                    auth=aiohttp.BasicAuth(body.client_id, body.client_secret),
                    data={
                        "grant_type": "authorization_code",
                        "code": body.code,
                        "redirect_uri": body.redirect_uri,
                        "code_verifier": body.code_verifier,
                    },
                    timeout=aiohttp.ClientTimeout(total=15),
                ) as resp:
                    return {"status": resp.status, "body": await resp.json()}
        except (aiohttp.ClientError, ValueError) as error:
            logger.warning(f"Telegram OAuth relay token request failed: {error!r}")
            raise HTTPException(status_code=502, detail="Telegram did not respond")
