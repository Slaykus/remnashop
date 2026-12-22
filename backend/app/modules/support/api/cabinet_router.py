import re
from typing import Any
from urllib.parse import quote

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from redis.asyncio import Redis

from app.api.dependencies.public import get_cabinet_user
from app.modules.support.bridge import (
    SupportBridge,
    SupportNotConfiguredError,
    SupportUnavailableError,
)
from app.modules.users import UserDto

router = APIRouter(prefix="/support", tags=["support"])

_MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
_UPLOAD_CHUNK = 64 * 1024
_OWNED_FILES_TTL = 60

# the filename goes into the support service URL and the response header; a character
# whitelist is cheaper than any normalization and blocks traversal, slashes and quotes
_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")

# types safe to serve inline from our own domain: the browser doesn't execute them.
# svg is deliberately absent — it can carry a script
_INLINE_TYPES = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "gif": "image/gif",
    "webp": "image/webp",
}


class SendMessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


def _guard(error: Exception) -> HTTPException:
    if isinstance(error, SupportNotConfiguredError):
        return HTTPException(status_code=503, detail="Support service not configured")
    return HTTPException(status_code=502, detail=str(error))


def _rewrite_file_url(msg: dict[str, Any]) -> dict[str, Any]:
    """The raw stored filename becomes a browser-accessible proxy URL."""
    if msg.get("file_url"):
        msg["file_url"] = f"/api/support/files/{msg['file_url']}"
    return msg


@router.post("/message")
@inject
async def send_message(
    payload: SendMessageRequest,
    bridge: FromDishka[SupportBridge],
    actor: UserDto = Depends(get_cabinet_user),
) -> dict[str, Any]:
    try:
        return _rewrite_file_url(
            await bridge.send_message(
                web_user_id=actor.id,
                text=payload.text,
                display_name=actor.name or "",
                panel_telegram_id=actor.telegram_id,
                username=actor.username,
            )
        )
    except (SupportNotConfiguredError, SupportUnavailableError) as error:
        raise _guard(error)


@router.get("/messages")
@inject
async def get_messages(
    bridge: FromDishka[SupportBridge],
    since_id: int = Query(default=0, ge=0),
    actor: UserDto = Depends(get_cabinet_user),
) -> list[dict[str, Any]]:
    try:
        return [_rewrite_file_url(m) for m in await bridge.get_messages(actor.id, since_id)]
    except (SupportNotConfiguredError, SupportUnavailableError) as error:
        raise _guard(error)


@router.get("/ticket-status")
@inject
async def get_ticket_status(
    bridge: FromDishka[SupportBridge],
    actor: UserDto = Depends(get_cabinet_user),
) -> dict[str, Any]:
    try:
        return await bridge.get_ticket_status(actor.id)
    except (SupportNotConfiguredError, SupportUnavailableError) as error:
        raise _guard(error)


@router.post("/upload")
@inject
async def upload_file(
    request: Request,
    bridge: FromDishka[SupportBridge],
    file: UploadFile = File(...),
    actor: UserDto = Depends(get_cabinet_user),
) -> dict[str, Any]:
    # size is checked before reading and again while reading: a whole large body in
    # memory before the limit check let a few parallel uploads exhaust the container
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > _MAX_UPLOAD_BYTES * 2:
        raise HTTPException(status_code=413, detail="File too large (max 10 MB)")

    content = bytearray()
    while chunk := await file.read(_UPLOAD_CHUNK):
        content.extend(chunk)
        if len(content) > _MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="File too large (max 10 MB)")

    try:
        result = await bridge.upload_file(
            web_user_id=actor.id,
            display_name=actor.name or "",
            filename=file.filename or "file",
            content=bytes(content),
            content_type=file.content_type or "application/octet-stream",
            panel_telegram_id=actor.telegram_id,
            username=actor.username,
        )
        return _rewrite_file_url(result)
    except (SupportNotConfiguredError, SupportUnavailableError) as error:
        raise _guard(error)


async def _owns_file(
    bridge: SupportBridge, redis: Redis, web_user_id: int, filename: str
) -> bool:
    """Whether the file appears in this user's own ticket thread.

    The name set is cached in Redis for a minute; the cache is positive-only, so a
    just-uploaded file opens immediately instead of waiting out the TTL.
    """
    key = f"support:files:{web_user_id}"
    if await redis.sismember(key, filename):
        return True
    messages = await bridge.get_messages(web_user_id, 0)
    names = {m["file_url"] for m in messages if m.get("file_url")}
    if names:
        await redis.sadd(key, *names)
        await redis.expire(key, _OWNED_FILES_TTL)
    return filename in names


@router.get("/files/{filename}")
@inject
async def proxy_file(
    filename: str,
    bridge: FromDishka[SupportBridge],
    redis: FromDishka[Redis],
    actor: UserDto = Depends(get_cabinet_user),
) -> Response:
    """Serves a ticket attachment to its owner only.

    404 (not 403) for a foreign file: 403 would confirm the file exists. The
    Content-Type is derived from a whitelist, never inherited from the support
    service — an inherited type could serve executable html/svg from our domain.
    """
    if not _FILENAME_RE.match(filename):
        raise HTTPException(status_code=404, detail="File not found")
    try:
        if not await _owns_file(bridge, redis, actor.id, filename):
            raise HTTPException(status_code=404, detail="File not found")
        content = await bridge.get_file(filename)
    except (SupportNotConfiguredError, SupportUnavailableError) as error:
        raise _guard(error)

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    content_type = _INLINE_TYPES.get(ext)
    disposition = "inline" if content_type else "attachment"
    content_type = content_type or "application/octet-stream"
    return Response(
        content=content,
        media_type=content_type,
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(filename)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=60",
        },
    )