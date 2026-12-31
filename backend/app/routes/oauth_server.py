"""Lets apps such as Claude and ChatGPT sign a person in to use /mcp.

OAuth 2.1 as the MCP specification asks for it: discovery documents, PKCE,
rotating refresh tokens. The person approves on the web app's /connect page,
which calls routes/connected_apps.py.
"""

import re
from datetime import datetime, timedelta
from typing import Optional
from urllib.parse import urlencode, urlsplit

import jwt
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth import oauth_clients
from ..core.config import FRONTEND_URL, JWT_ALGORITHM, SECRET_KEY
from ..database import get_session
from ..mcp_keyless import caller_ip
from ..services.connected_apps import InvalidGrantError, IssuedTokens

router = APIRouter()

ISSUER = FRONTEND_URL.rstrip("/")
RESOURCE = f"{ISSUER}/mcp"
READ, WRITE = "inventory:read", "inventory:write"
REQUEST_MINUTES = 30
MAX_STATE_LENGTH = 2000
_REQUEST_AUDIENCE = "oauth-request"
_NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
async def resource_metadata():
    return {
        "resource": RESOURCE,
        "resource_name": "Binventory",
        "authorization_servers": [ISSUER],
        "scopes_supported": [READ, WRITE],
        "bearer_methods_supported": ["header"],
    }


@router.get("/.well-known/oauth-authorization-server")
async def server_metadata():
    return {
        "issuer": ISSUER,
        "authorization_endpoint": f"{ISSUER}/oauth/authorize",
        "token_endpoint": f"{ISSUER}/oauth/token",
        "registration_endpoint": f"{ISSUER}/oauth/register",
        "revocation_endpoint": f"{ISSUER}/oauth/revoke",
        "scopes_supported": [READ, WRITE],
        "response_types_supported": ["code"],
        "response_modes_supported": ["query"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": ["none"],
        "revocation_endpoint_auth_methods_supported": ["none"],
        "code_challenge_methods_supported": ["S256"],
        "client_id_metadata_document_supported": True,
        "authorization_response_iss_parameter_supported": True,
    }


def reply_url(redirect_uri: str, state: Optional[str], **params) -> str:
    """Where to send the browser back to, with the answer for the app."""
    if state is not None:
        params["state"] = state
    params["iss"] = ISSUER
    return f"{redirect_uri}{'&' if urlsplit(redirect_uri).query else '?'}{urlencode(params)}"


def _is_our_resource(value: Optional[str]) -> bool:
    return value is None or value.rstrip("/") == RESOURCE


@router.get("/oauth/authorize")
async def authorize(request: Request):
    query = request.query_params
    client_id, redirect_uri = query.get("client_id", ""), query.get("redirect_uri", "")
    try:
        # The address is only trusted once the app is known to own it. Until
        # then the person gets a page here, and is never sent anywhere.
        client = await oauth_clients.get_client(client_id, caller_ip(request.scope))
        if not oauth_clients.allows_redirect(client, redirect_uri):
            raise oauth_clients.ClientError("it asked to return to an address it didn't register")
    except oauth_clients.ClientError as exc:
        return RedirectResponse(f"/connect?{urlencode({'problem': str(exc)})}", status_code=302, headers=_NO_STORE)

    state = query.get("state")
    error = None
    if state is not None and len(state) > MAX_STATE_LENGTH:
        state, error = None, ("invalid_request", "state is too long")
    elif any(len(query.getlist(name)) > 1 for name in query.keys() if name != "resource"):
        error = ("invalid_request", "a parameter was sent twice")
    elif query.get("response_type") != "code":
        error = ("unsupported_response_type", "response_type must be code")
    elif query.get("code_challenge_method") != "S256" or not re.fullmatch(
        r"[A-Za-z0-9_-]{43}", query.get("code_challenge", "")
    ):
        error = ("invalid_request", "PKCE with S256 is required")
    elif not all(_is_our_resource(value) for value in query.getlist("resource")):
        error = ("invalid_target", f"the resource must be {RESOURCE}")
    if error:
        url = reply_url(redirect_uri, state, error=error[0], error_description=error[1])
        return RedirectResponse(url, status_code=302, headers=_NO_STORE)

    # Scopes we don't have are left out, as OAuth allows. Asking for none of
    # ours means the default. Either way the person sees and can reduce it.
    asked = set(query.get("scope", "").split()) & {READ, WRITE}
    token = jwt.encode(
        {
            "aud": _REQUEST_AUDIENCE,
            "exp": datetime.utcnow() + timedelta(minutes=REQUEST_MINUTES),
            "client_id": client.id,
            "name": client.name,
            "host": client.host,
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": query["code_challenge"],
            "write": WRITE in asked or not asked,
        },
        SECRET_KEY,
        algorithm=JWT_ALGORITHM,
    )
    return RedirectResponse(f"/connect?request={token}", status_code=302, headers=_NO_STORE)


def read_request(token: str) -> Optional[dict]:
    """What authorize() signed, or None if it's invalid or too old."""
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM], audience=_REQUEST_AUDIENCE)
    except jwt.InvalidTokenError:
        return None


def _error(code: str, description: str) -> JSONResponse:
    return JSONResponse({"error": code, "error_description": description}, status_code=400, headers=_NO_STORE)


@router.post("/oauth/register", status_code=201)
async def register(request: Request):
    try:
        metadata = await request.json()
    except (ValueError, RecursionError):
        metadata = None
    if not isinstance(metadata, dict):
        return _error("invalid_client_metadata", "Send a JSON object.")
    try:
        client = oauth_clients.register(metadata)
    except oauth_clients.ClientError as exc:
        return _error("invalid_redirect_uri" if "redirect_uri" in str(exc) else "invalid_client_metadata", str(exc))
    return JSONResponse(
        {
            "client_id": client.id,
            "client_name": client.name,
            "redirect_uris": list(client.redirect_uris),
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        },
        status_code=201,
        headers=_NO_STORE,
    )


async def _form(request: Request) -> dict[str, str]:
    return {key: value for key, value in (await request.form()).items() if isinstance(value, str)}


@router.post("/oauth/token")
async def token(request: Request, session: AsyncSession = Depends(get_session)):
    form = await _form(request)
    client_id = form.get("client_id", "")
    if not client_id:
        return _error("invalid_request", "client_id is required.")
    if not _is_our_resource(form.get("resource")):
        return _error("invalid_target", f"The resource must be {RESOURCE}.")

    try:
        if form.get("grant_type") == "authorization_code":
            tokens = await services.connected_apps.exchange_code(
                session, form.get("code", ""), client_id, form.get("redirect_uri"), form.get("code_verifier", "")
            )
        elif form.get("grant_type") == "refresh_token":
            tokens = await services.connected_apps.refresh(session, form.get("refresh_token", ""), client_id)
        else:
            return _error("unsupported_grant_type", "Use authorization_code or refresh_token.")
    except InvalidGrantError as exc:
        return _error("invalid_grant", str(exc))
    return JSONResponse(_token_response(tokens), headers=_NO_STORE)


def _token_response(tokens: IssuedTokens) -> dict:
    return {
        "access_token": tokens.access_token,
        "token_type": "Bearer",
        "expires_in": tokens.expires_in,
        "refresh_token": tokens.refresh_token,
        "scope": f"{READ} {WRITE}" if tokens.can_write else READ,
    }


@router.post("/oauth/revoke")
async def revoke(request: Request, session: AsyncSession = Depends(get_session)):
    form = await _form(request)
    # Always 200, so this can't be used to test whether a token exists.
    await services.connected_apps.revoke_token(session, form.get("token", ""), form.get("client_id", ""))
    return JSONResponse({}, headers=_NO_STORE)
