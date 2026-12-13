from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter
from pydantic import BaseModel

from app.modules.plans.addon_repository import AddOnRepository

router = APIRouter(prefix="/addons", tags=["addons"])


class AddonCatalogItem(BaseModel):
    id: int
    name: str
    type: str
    amount: int
    base_price: str
    overrides: list[dict]


class AddonCatalogResponse(BaseModel):
    items: list[AddonCatalogItem]


@router.get("/catalog", response_model=AddonCatalogResponse)
@inject
async def addons_catalog(use_case: FromDishka[AddOnRepository]) -> AddonCatalogResponse:
    addons = await use_case.list_all()
    return AddonCatalogResponse(
        items=[
            AddonCatalogItem(
                id=a.id,
                name=a.name,
                type=a.type.value,
                amount=a.amount,
                base_price=str(a.base_price),
                overrides=[{"currency": o.currency.value, "price": str(o.price)} for o in a.overrides],
            )
            for a in addons
            if a.is_active
        ]
    )