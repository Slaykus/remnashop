"""
Пересылка обмена кода Telegram для кабинета: адреса Telegram зашиты, ответ
отдаётся как есть, сбой сети — 502, а не падение.
"""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from src.web.endpoints import internal_telegram_oauth as relay


def _client(calls: list, response=None, error=None):
    class Client:
        def __init__(self, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, auth, data):
            calls.append((url, auth, data))
            if error:
                raise error
            return response

        async def get(self, url):
            calls.append((url,))
            if error:
                raise error
            return response

    return Client


async def test_token_goes_only_to_telegram_and_comes_back_as_is(monkeypatch) -> None:
    calls: list = []
    resp = SimpleNamespace(status_code=200, json=lambda: {"error": "invalid_grant"})
    monkeypatch.setattr(relay.httpx, "AsyncClient", _client(calls, resp))
    out = await relay.exchange_code(
        relay.TokenExchangeRequest(
            client_id="1", client_secret="s", code="c", code_verifier="v",
            redirect_uri="https://raincore.net/auth/telegram/callback",
        )
    )
    assert out == {"status": 200, "body": {"error": "invalid_grant"}}
    url, auth, data = calls[0]
    assert url == "https://oauth.telegram.org/token" and auth == ("1", "s")
    assert data["grant_type"] == "authorization_code" and data["code_verifier"] == "v"


async def test_network_failure_is_502(monkeypatch) -> None:
    monkeypatch.setattr(relay.httpx, "AsyncClient", _client([], error=relay.httpx.ConnectError("down")))
    with pytest.raises(HTTPException) as e:
        await relay.jwks()
    assert e.value.status_code == 502
