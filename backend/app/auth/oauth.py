import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

import jwt
from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.config import Config
from starlette.responses import RedirectResponse

from ..core.config import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    API_TOKEN,
    FRONTEND_URL,
    GITHUB_CLIENT_ID,
    GITHUB_CLIENT_SECRET,
    JWT_ALGORITHM,
    SECRET_KEY,
)
from ..database import get_session
from ..models import MCPCredentialScope, User
from .mcp_tokens import TOKEN_PREFIX

# Who the static API_TOKEN acts as.
API_TOKEN_USERNAME = "api-token"

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token", auto_error=False)

router = APIRouter()

config = Config()
config.environ = {
    "GITHUB_CLIENT_ID": GITHUB_CLIENT_ID,
    "GITHUB_CLIENT_SECRET": GITHUB_CLIENT_SECRET,
}

oauth = OAuth(config)
oauth.register(
    name="github",
    client_id=config.get("GITHUB_CLIENT_ID"),
    client_secret=config.get("GITHUB_CLIENT_SECRET"),
    access_token_url="https://github.com/login/oauth/access_token",
    access_token_params=None,
    authorize_url="https://github.com/login/oauth/authorize",
    authorize_params=None,
    api_base_url="https://api.github.com/",
    client_kwargs={"scope": "user:email"},
)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=JWT_ALGORITHM)


def _account_stamp(user: User) -> str:
    """Ties a sign-in to this account as it is now. It stops matching when the
    password or second factor changes, and for a later account with the same
    name (the id alone isn't enough, since SQLite can use one again)."""
    state = f"{user.id} {user.created_at.isoformat()} {user.password_hash} {user.totp_secret}"
    return hmac.new(SECRET_KEY.encode(), state.encode(), hashlib.sha256).hexdigest()[:32]


def create_session_token(user: User) -> str:
    return create_access_token(
        data={"sub": user.username, "account": _account_stamp(user)},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )


@dataclass(frozen=True)
class ApiKey:
    """A token from the agent access page. It belongs to one workspace, not to
    a person."""

    id: int
    workspace_id: int
    can_write: bool


async def get_caller(
    token: Optional[str] = Depends(oauth2_scheme), session: AsyncSession = Depends(get_session)
) -> str | ApiKey:
    """Resolve the caller's identity from a bearer token: a username, or a
    token from the agent access page.

    Accepts either a GitHub-issued JWT (from the web login flow) or the
    static API_TOKEN (for machine clients like the MCP server / a custom
    harness that can't do an interactive OAuth redirect). A JWT stops working
    once its account is deleted, even if someone registers the name again.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not token:
        raise credentials_exception

    if token.startswith(TOKEN_PREFIX):
        # Imported here because services import from this package.
        from ..services.mcp_credentials import get_credential_by_token

        credential = await get_credential_by_token(session, token)
        if credential is None:
            raise credentials_exception
        return ApiKey(
            id=credential.id,
            workspace_id=credential.workspace_id,
            can_write=credential.scope == MCPCredentialScope.read_write,
        )

    if API_TOKEN and secrets.compare_digest(token, API_TOKEN):
        return API_TOKEN_USERNAME

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM])
        username: str = payload.get("sub")
    except jwt.InvalidTokenError:
        raise credentials_exception

    user = await session.scalar(select(User).where(User.username == username)) if username else None
    # Tokens from before the stamp was added have none; they last a day.
    if user is None or payload.get("account", _account_stamp(user)) != _account_stamp(user):
        raise credentials_exception
    return username


async def get_current_user(caller: str | ApiKey = Depends(get_caller)) -> str:
    """The signed-in person's username. Tokens from the agent access page
    aren't a person, so they're refused; get_access lets them in."""
    if isinstance(caller, ApiKey):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This needs a signed-in person, not a token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return caller


async def get_current_user_optional(
    token: Optional[str] = Depends(oauth2_scheme), session: AsyncSession = Depends(get_session)
) -> Optional[str]:
    """Like get_current_user, but returns None instead of raising when
    there's no (or an invalid) token - for endpoints that behave
    differently for logged-in vs anonymous callers rather than requiring
    auth outright (e.g. accepting an invitation)."""
    if not token:
        return None
    try:
        return await get_current_user(await get_caller(token, session))
    except HTTPException:
        return None


def _github_is_set_up() -> bool:
    return bool(GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET)


@router.get("/methods")
async def sign_in_methods():
    """Public: what the sign-in page can offer besides a password."""
    return {"github": _github_is_set_up()}


@router.get("/login")
async def login(request: Request):
    if not _github_is_set_up():
        raise HTTPException(status_code=404, detail="Signing in with GitHub isn't set up here.")
    redirect_uri = request.url_for("auth_callback")
    return await oauth.github.authorize_redirect(request, redirect_uri)


@router.get("/callback")
async def auth_callback(request: Request, session: AsyncSession = Depends(get_session)):
    token = await oauth.github.authorize_access_token(request)
    user = await oauth.github.get("user", token=token)
    user_data = user.json()

    # Imported here because services import from this package.
    from ..services.workspaces import get_or_create_user

    access_token = create_session_token(await get_or_create_user(session, user_data["login"]))

    redirect_url = f"{FRONTEND_URL}/login?access_token={access_token}"
    return RedirectResponse(url=redirect_url)
