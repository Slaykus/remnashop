from app.modules.gifts.api.cabinet_router import router as gifts_cabinet_router
from app.modules.gifts.api.public_router import router as gifts_public_router

__all__ = [
    "gifts_cabinet_router",
    "gifts_public_router",
]
