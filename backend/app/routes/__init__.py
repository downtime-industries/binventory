from .account import router as account_router
from .admin import router as admin_router
from .attachments import router as attachments_router
from .auth import router as auth_password_router
from .autofill import router as autofill_router
from .claims import router as claims_router
from .connected_apps import router as connected_apps_router
from .internal import router as internal_router
from .items import router as items_router
from .locations import router as locations_router
from .mcp_credentials import router as mcp_credentials_router
from .memberships import router as memberships_router
from .oauth_server import router as oauth_server_router
from .labels import router as labels_router
from .report import router as report_router
from .security import router as security_router
from .tags import router as tags_router
from .workspaces import router as workspaces_router

__all__ = [
    "account_router",
    "admin_router",
    "items_router",
    "locations_router",
    "security_router",
    "tags_router",
    "workspaces_router",
    "memberships_router",
    "claims_router",
    "connected_apps_router",
    "oauth_server_router",
    "auth_password_router",
    "attachments_router",
    "autofill_router",
    "labels_router",
    "report_router",
    "mcp_credentials_router",
    "internal_router",
]
