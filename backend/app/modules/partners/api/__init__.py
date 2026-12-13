from app.modules.partners.api.admin_router import router as partners_admin_router
from app.modules.partners.api.cabinet_router import router as partners_cabinet_router

__all__ = [
    "partners_admin_router",
    "partners_cabinet_router",
]
