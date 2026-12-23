from typing import Any, Final, Optional

import jwt
import os
from authlib.integrations.httpx_client import AsyncOAuth2Client

from app.core.error_codes import ErrorCode
from app.core.exceptions import AuthenticationError
from app.modules.oauth.providers.base import OAuthProfile, build_authorization_url

_AUTHORIZE_ENDPOINT: Final[str] = "https://oauth.telegram.org/auth"
_TOKEN_ENDPOINT: Final[str] = "https://oauth.telegram.org/token"
_RELAY_SECRET_HEADER: Final[str] = "x-internal-relay-secret"


def _decode_id_token_payload(id_token: str) -> dict[str, Any]:
    # the token response comes server-to-server over TLS, authenticated by
    # client_secret, so the payload is decoded without a signature check
    result: dict[str, Any] = jwt.decode(id_token, options={"verify_signature": False})
    return result


class TelegramOAuthClient:
    requires_pkce = True

    def __init__(self, client_id: str, client_secret: str) -> None:
        self._client_id = client_id
        self._client_secret = client_secret

    async def authorization_url(
        self, redirect_uri: str, state: str, code_verifier: Optional[str]
    ) -> str:
        return await build_authorization_url(
            client_id=self._client_id,
            client_secret=self._client_secret,
            endpoint=_AUTHORIZE_ENDPOINT,
            scope="openid profile",
            redirect_uri=redirect_uri,
            state=state,
            code_verifier=code_verifier,
        )

    async def fetch_identity(
        self, redirect_uri: str, code: str, code_verifier: Optional[str]
    ) -> OAuthProfile:
        token = await self._fetch_token(redirect_uri, code, code_verifier)
        payload = _decode_id_token_payload(token["id_token"])
        return OAuthProfile(
            external_id=str(payload["id"]),
            login=payload.get("username"),
            name=payload.get("name"),
            language=payload.get("locale"),
        )

    async def _fetch_token(
        self, redirect_uri: str, code: str, code_verifier: Optional[str]
    ) -> dict[str, Any]:
        relay_url = os.environ.get("TELEGRAM_OAUTH_RELAY_URL", "").strip()
        if relay_url:
            # RF: the api process cannot reach oauth.telegram.org; the telegram
            # process forwards the exchange verbatim through its own proxy
            import httpx

            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.post(
                    f"{relay_url.rstrip('/')}/internal/telegram-oauth/token",
                    headers={
                        _RELAY_SECRET_HEADER: os.environ.get("TELEGRAM_OAUTH_RELAY_SECRET", "")
                    },
                    json={
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                        "code": code,
                        "code_verifier": code_verifier or "",
                        "redirect_uri": redirect_uri,
                    },
                )
            data = resp.json()
            if resp.status_code != 200 or data.get("status") != 200:
                raise AuthenticationError(
                    "Telegram OAuth exchange failed", code=ErrorCode.OAUTH_PROVIDER_UNREACHABLE
                )
            return data["body"]
        async with AsyncOAuth2Client(
            self._client_id,
            self._client_secret,
            redirect_uri=redirect_uri,
        ) as client:
            return await client.fetch_token(
                _TOKEN_ENDPOINT,
                code=code,
                code_verifier=code_verifier,
                redirect_uri=redirect_uri,
            )
