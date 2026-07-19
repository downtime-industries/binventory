import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from .auth.oauth import router as auth_router
from .core.config import FRONTEND_URL, SECRET_KEY
from .database import init_db
from .routes import (
    attachments_router,
    auth_password_router,
    internal_router,
    items_router,
    locations_router,
    mcp_credentials_router,
    memberships_router,
    tags_router,
    workspaces_router,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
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
app.include_router(locations_router, prefix="/api", tags=["Locations"])
app.include_router(tags_router, prefix="/api", tags=["Tags"])
app.include_router(workspaces_router, prefix="/api", tags=["Workspaces"])
app.include_router(memberships_router, prefix="/api", tags=["Members"])
app.include_router(attachments_router, prefix="/api", tags=["Attachments"])
app.include_router(mcp_credentials_router, prefix="/api", tags=["MCP Credentials"])
app.include_router(internal_router, prefix="/api", tags=["Internal"])
app.include_router(auth_router, prefix="/api/auth", tags=["Auth"])
app.include_router(auth_password_router, prefix="/api/auth", tags=["Auth"])

static_files_dir = os.environ.get("STATIC_FILES_DIR", "../static")
static_root = Path(static_files_dir).resolve() if os.path.exists(static_files_dir) else None

if static_root is not None:
    app.mount("/assets", StaticFiles(directory=str(static_root / "assets")), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def serve_frontend(path: str):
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
            return FileResponse(index_path)
        else:
            raise HTTPException(status_code=404, detail="Resource not found")


@app.get("/api/healthcheck", tags=["Health"])
async def healthcheck():
    return {"status": "ok"}
