import os
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from mcp.server.transport_security import TransportSecuritySettings
from starlette.middleware.sessions import SessionMiddleware

from .auth.oauth import router as auth_router
from .core import config
from .core.config import FRONTEND_URL, SECRET_KEY
from .database import AsyncSessionLocal, init_db
from .mcp_server import BodyLimitMiddleware, MCPTokenAuthMiddleware
from .mcp_server import mcp as mcp_server
from .routes import (
    account_router,
    admin_router,
    attachments_router,
    auth_password_router,
    autofill_router,
    labels_router,
    report_router,
    claims_router,
    connected_apps_router,
    desks_router,
    internal_router,
    items_router,
    join_links_router,
    loans_router,
    locations_router,
    mcp_credentials_router,
    memberships_router,
    oauth_server_router,
    security_router,
    tags_router,
    trainings_router,
    webhooks_router,
    workspaces_router,
)
from .services import keyless, relevan, search_index, webhooks

# Mounted below at /mcp so the MCP HTTP transport rides the same process,
# port, and Cloudflare Tunnel route as the REST API - no separate
# binventory-mcp container/ingress needed for the hosted deployment. Path
# is "/" here because it's mounted under the "/mcp" prefix already; leaving
# it at the FastMCP default of "/mcp" would make the combined route
# "/mcp/mcp". Host/Origin allowlisting (DNS-rebinding protection, on by
# default) reuses FRONTEND_URL - the same public hostname already required
# for CORS - rather than a new env var.
mcp_server.settings.streamable_http_path = "/"
mcp_server.settings.transport_security = TransportSecuritySettings(
    allowed_hosts=[urlparse(FRONTEND_URL).netloc],
    allowed_origins=[FRONTEND_URL],
)
# Must be called once, before referencing mcp_server.session_manager below -
# it lazily creates the session manager as a side effect.
mcp_http_app = mcp_server.streamable_http_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # The mounted MCP app's own lifespan isn't run automatically just
    # because it's mounted (Starlette only runs the root app's lifespan
    # handlers) - its session manager needs this explicit run(), or every
    # MCP request fails with "Task group is not initialized".
    async with AsyncExitStack() as stack:
        await stack.enter_async_context(mcp_server.session_manager.run())
        await init_db()
        if config.KEYLESS_ENABLED:
            await stack.enter_async_context(keyless.expiry_task(AsyncSessionLocal))
        await stack.enter_async_context(webhooks.delivery_task(AsyncSessionLocal))
        if relevan.enabled():
            await stack.enter_async_context(search_index.sync_task(AsyncSessionLocal))
        yield


app = FastAPI(title="Binventory API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_URL],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Required for OAuth's redirect-based login flow (CSRF state, PKCE verifier).
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY)

app.include_router(items_router, prefix="/api", tags=["Items"])
app.include_router(loans_router, prefix="/api", tags=["Loans"])
app.include_router(join_links_router, prefix="/api", tags=["Join link"])
app.include_router(desks_router, prefix="/api", tags=["Front desk"])
app.include_router(webhooks_router, prefix="/api", tags=["Webhooks"])
app.include_router(locations_router, prefix="/api", tags=["Locations"])
app.include_router(tags_router, prefix="/api", tags=["Tags"])
app.include_router(trainings_router, prefix="/api", tags=["Trainings"])
app.include_router(workspaces_router, prefix="/api", tags=["Workspaces"])
app.include_router(account_router, prefix="/api", tags=["Account"])
app.include_router(security_router, prefix="/api", tags=["Account"])
app.include_router(memberships_router, prefix="/api", tags=["Members"])
app.include_router(claims_router, prefix="/api", tags=["Claims"])
app.include_router(attachments_router, prefix="/api", tags=["Attachments"])
app.include_router(autofill_router, prefix="/api", tags=["Autofill"])
app.include_router(report_router, prefix="/api", tags=["Report"])
app.include_router(labels_router, prefix="/api", tags=["Labels"])
app.include_router(mcp_credentials_router, prefix="/api", tags=["MCP Credentials"])
app.include_router(connected_apps_router, prefix="/api", tags=["Connected Apps"])
app.include_router(admin_router, prefix="/api", tags=["Admin"])
app.include_router(internal_router, prefix="/api", tags=["Internal"])
app.include_router(auth_router, prefix="/api/auth", tags=["Auth"])
app.include_router(auth_password_router, prefix="/api/auth", tags=["Auth"])
app.include_router(oauth_server_router, tags=["OAuth"])

class _RewritePathASGI:
    """Forwards to `app` with scope["path"] rewritten to "/" first.

    Starlette's Mount only matches a path *strictly longer* than its prefix
    (its regex needs a "/" to capture as the remainder) - a bare "/mcp" with
    no trailing slash doesn't match it at all. That's not just a redirect:
    with the catch-all frontend route also registered, the router falls
    through to it, which *does* match the path (any path) but only accepts
    GET, producing a bare 405 for POST/DELETE with no indication anything's
    misrouted. This is a second, direct registration for the exact
    no-trailing-slash path so both spellings reach the same handler.
    """

    def __init__(self, app):
        self._app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            scope = {**scope, "path": "/"}
        await self._app(scope, receive, send)


# Bearer-token-gated (workspace-scoped mcp_credentials, checked by
# MCPTokenAuthMiddleware) - must be mounted before the catch-all frontend
# route below, or that route's GET /{path:path} would swallow every GET to
# /mcp (the streamable-http transport opens a server-to-client stream with
# a GET) before it ever reaches the MCP app. Registered twice, at "/mcp"
# (exact) and "/mcp/" (prefix via Mount, also covers deeper paths) - see
# _RewritePathASGI above for why the exact-path registration is needed too.
_mcp_authed_app = BodyLimitMiddleware(MCPTokenAuthMiddleware(mcp_http_app))
app.add_route("/mcp", _RewritePathASGI(_mcp_authed_app))
app.mount("/mcp", _mcp_authed_app)


@app.get("/api/healthcheck", tags=["Health"])
async def healthcheck():
    return {"status": "ok"}


static_files_dir = os.environ.get("STATIC_FILES_DIR", "../static")
static_root = Path(static_files_dir).resolve() if os.path.exists(static_files_dir) else None

if static_root is not None:
    app.mount("/assets", StaticFiles(directory=str(static_root / "assets")), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def serve_frontend(path: str):
        # An unknown API route is a 404, not a page. It also has to look the
        # same as what auth/admin.py returns.
        # Apps also probe for discovery documents we don't have, and a page in
        # reply would look like a broken one.
        if path.startswith(("api/", "oauth/", ".well-known/")):
            raise HTTPException(status_code=404)
        index_path = static_root / "index.html"
        # Resolve first, then require the result to still be inside
        # static_root - a bare string join here previously let a path like
        # ../../app/data/.secret_key escape the static directory entirely
        # and read arbitrary files on disk (CVE-worthy: it leaked this
        # app's own JWT-signing key when SECRET_KEY isn't set via env).
        candidate = (static_root / path).resolve()
        if candidate.is_relative_to(static_root) and candidate.is_file():
            return FileResponse(candidate)
        elif index_path.is_file():
            # Another site must not be able to frame the page that approves apps.
            return FileResponse(index_path, headers={"Content-Security-Policy": "frame-ancestors 'none'"})
        else:
            raise HTTPException(status_code=404, detail="Resource not found")
