"""Public help articles (markdown). Zero-session: the cabinet's guides section."""

from typing import Optional

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text

from app.core.db.uow import UnitOfWork

router = APIRouter(prefix="/guides", tags=["guides"])


class GuideListItem(BaseModel):
    slug: str
    category: str
    title: str
    summary: str


class GuideDetail(GuideListItem):
    body: str


_LIST_SQL = text(
    """
    SELECT g.slug, g.category, t.title, t.summary
    FROM guides g
    JOIN guide_translations t ON t.guide_id = g.id
    WHERE g.published
      AND t.locale = COALESCE(
          (SELECT locale FROM guide_translations WHERE guide_id = g.id AND locale = :lang),
          (SELECT locale FROM guide_translations WHERE guide_id = g.id AND locale = 'ru'),
          (SELECT min(locale) FROM guide_translations WHERE guide_id = g.id)
      )
    ORDER BY g.position, g.id
    """
)

_DETAIL_SQL = text(
    """
    SELECT g.slug, g.category, t.title, t.summary, t.body
    FROM guides g
    JOIN guide_translations t ON t.guide_id = g.id
    WHERE g.published AND g.slug = :slug
      AND t.locale = COALESCE(
          (SELECT locale FROM guide_translations WHERE guide_id = g.id AND locale = :lang),
          (SELECT locale FROM guide_translations WHERE guide_id = g.id AND locale = 'ru'),
          (SELECT min(locale) FROM guide_translations WHERE guide_id = g.id)
      )
    """
)


@router.get("", response_model=list[GuideListItem])
@inject
async def list_guides(
    uow: FromDishka[UnitOfWork],
    lang: Optional[str] = Query(default=None, max_length=8),
) -> list[GuideListItem]:
    async with uow:
        rows = (await uow.session.execute(_LIST_SQL, {"lang": lang or "ru"})).mappings().all()
    return [GuideListItem(**dict(r)) for r in rows]


@router.get("/{slug}", response_model=GuideDetail)
@inject
async def get_guide(
    slug: str,
    uow: FromDishka[UnitOfWork],
    lang: Optional[str] = Query(default=None, max_length=8),
) -> GuideDetail:
    async with uow:
        row = (
            await uow.session.execute(_DETAIL_SQL, {"slug": slug, "lang": lang or "ru"})
        ).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Guide not found")
    return GuideDetail(**dict(row))