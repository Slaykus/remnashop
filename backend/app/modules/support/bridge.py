"""Bridge to the external AI-support service (ticket chat), env-gated.

The cabinet chat proxies to the support bot's /web/* API; the ticket stays web-side,
the real telegram id is passed so support can find the customer's subscription.
"""

import os
from typing import Any, Optional

import httpx


class SupportNotConfiguredError(Exception):
    pass


class SupportUnavailableError(Exception):
    pass


class SupportBridge:
    @property
    def _base(self) -> str:
        return os.environ.get("SUPPORT_BOT_URL", "").strip().rstrip("/")

    @property
    def _key(self) -> str:
        return os.environ.get("SUPPORT_BOT_KEY", "").strip()

    def _headers(self) -> dict[str, str]:
        return {"X-Internal-Key": self._key}

    def _check(self) -> None:
        if not self._base:
            raise SupportNotConfiguredError("Support service not configured")

    async def send_message(
        self,
        web_user_id: int,
        text: str,
        display_name: str,
        panel_telegram_id: Optional[int],
        username: Optional[str] = None,
    ) -> dict[str, Any]:
        self._check()
        try:
            async with httpx.AsyncClient() as client:
                r = await client.post(
                    f"{self._base}/web/message",
                    json={
                        "web_user_id": web_user_id,
                        "text": text,
                        "display_name": display_name,
                        "panel_telegram_id": panel_telegram_id,
                        "username": username,
                    },
                    headers=self._headers(),
                    timeout=30,
                )
                r.raise_for_status()
                return r.json()
        except (httpx.ConnectError, httpx.TimeoutException) as error:
            raise SupportUnavailableError("Support service unavailable") from error
        except httpx.HTTPStatusError as error:
            raise SupportUnavailableError(
                f"Support service returned {error.response.status_code}"
            ) from error

    async def get_messages(self, web_user_id: int, since_id: int = 0) -> list[dict[str, Any]]:
        self._check()
        try:
            async with httpx.AsyncClient() as client:
                r = await client.get(
                    f"{self._base}/web/messages/{web_user_id}",
                    params={"since_id": since_id},
                    headers=self._headers(),
                    timeout=10,
                )
                r.raise_for_status()
                return r.json()
        except (httpx.ConnectError, httpx.TimeoutException) as error:
            raise SupportUnavailableError("Support service unavailable") from error
        except httpx.HTTPStatusError as error:
            raise SupportUnavailableError(
                f"Support service returned {error.response.status_code}"
            ) from error

    async def get_ticket_status(self, web_user_id: int) -> dict[str, Any]:
        self._check()
        try:
            async with httpx.AsyncClient() as client:
                r = await client.get(
                    f"{self._base}/web/ticket/status/{web_user_id}",
                    headers=self._headers(),
                    timeout=10,
                )
                r.raise_for_status()
                return r.json()
        except (httpx.ConnectError, httpx.TimeoutException) as error:
            raise SupportUnavailableError("Support service unavailable") from error
        except httpx.HTTPStatusError as error:
            raise SupportUnavailableError(
                f"Support service returned {error.response.status_code}"
            ) from error

    async def upload_file(
        self,
        web_user_id: int,
        display_name: str,
        filename: str,
        content: bytes,
        content_type: str,
        panel_telegram_id: Optional[int] = None,
        username: Optional[str] = None,
    ) -> dict[str, Any]:
        self._check()
        try:
            async with httpx.AsyncClient() as client:
                r = await client.post(
                    f"{self._base}/web/message/file",
                    params={
                        k: v
                        for k, v in {
                            "web_user_id": web_user_id,
                            "display_name": display_name,
                            "panel_telegram_id": panel_telegram_id,
                            "username": username,
                        }.items()
                        if v is not None
                    },
                    files={"file": (filename, content, content_type)},
                    headers=self._headers(),
                    timeout=60,
                )
                r.raise_for_status()
                return r.json()
        except (httpx.ConnectError, httpx.TimeoutException) as error:
            raise SupportUnavailableError("Support service unavailable") from error
        except httpx.HTTPStatusError as error:
            raise SupportUnavailableError(
                f"Support service returned {error.response.status_code}"
            ) from error

    async def get_file(self, filename: str) -> bytes:
        self._check()
        try:
            async with httpx.AsyncClient() as client:
                r = await client.get(
                    f"{self._base}/files/{filename}",
                    headers=self._headers(),
                    timeout=30,
                )
                r.raise_for_status()
                return r.content
        except (httpx.ConnectError, httpx.TimeoutException) as error:
            raise SupportUnavailableError("Support service unavailable") from error
        except httpx.HTTPStatusError as error:
            raise SupportUnavailableError(
                f"Support service returned {error.response.status_code}"
            ) from error
