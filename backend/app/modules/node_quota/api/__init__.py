from app.modules.node_quota.api.admin_router import router as node_quota_admin_router
from app.modules.node_quota.api.router import router as node_quota_router

__all__ = ["node_quota_admin_router", "node_quota_router"]