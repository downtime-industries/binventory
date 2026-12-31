from .account import router as account_router
from .admin import router as admin_router
from .attachments import router as attachments_router
from .auth import router as auth_password_router
from .autofill import router as autofill_router
from .claims import router as claims_router
from .connected_apps import router as connected_apps_router
from .desks import router as desks_router
from .internal import router as internal_router
from .items import router as items_router
from .join_links import router as join_links_router
from .loans import router as loans_router
from .locations import router as locations_router
from .mcp_credentials import router as mcp_credentials_router
from .memberships import router as memberships_router
from .oauth_server import router as oauth_server_router
from .labels import router as labels_router
from .report import router as report_router
from .security import router as security_router
from .tags import router as tags_router
from .trainings import router as trainings_router
from .webhooks import router as webhooks_router
from .workspaces import router as workspaces_router

__all__ = [
    "desks_router",
    "account_router",
    "admin_router",
    "items_router",
    "join_links_router",
    "loans_router",
    "locations_router",
    "security_router",
    "tags_router",
    "trainings_router",
    "webhooks_router",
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
