"""The web app's side of connecting an app: approving it, and ending it later."""

from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth import oauth_clients
from ..auth.oauth import get_current_user
from ..auth.workspace import get_current_user_id, get_current_workspace
from ..database import get_session
from ..schemas import ConnectApproval, ConnectedAppOut, ConnectReply, ConnectRequestOut
from .oauth_server import read_request, reply_url

router = APIRouter()


def _get_request(request: str) -> dict:
    details = read_request(request)
    if details is None:
        raise HTTPException(status_code=404, detail="This request has expired. Start again from the app.")
    return details


@router.get("/connect", response_model=ConnectRequestOut)
async def preview_request(response: Response, request: str):
    """Public: it only repeats what the link already says."""
    details = _get_request(request)
    response.headers["Cache-Control"] = "no-store"
    uri = details["redirect_uri"]
    parts = urlsplit(uri)
    return ConnectRequestOut(
        name=details["name"],
        host=details["host"],
        returns_to=parts.netloc if parts.scheme in ("https", "http") else f"{parts.scheme}://",
        is_local=parts.scheme != "https" or oauth_clients.is_loopback(uri),
        wants_write=details["write"],
        cancel_url=reply_url(uri, details["state"], error="access_denied", error_description="The user said no."),
    )


@router.post("/connect", response_model=ConnectReply)
async def approve_request(
    data: ConnectApproval,
    username: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    details = _get_request(data.request)
    user = await services.workspaces.get_or_create_user(session, username)
    if await services.workspaces.get_membership(session, user.id, data.workspace_id) is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    effective = await services.entitlements.get_effective_entitlements(session, data.workspace_id)
    if not effective.mcp_enabled:
        raise HTTPException(status_code=402, detail="Agent access isn't included in this workspace's current plan.")

    client = oauth_clients.Client(details["client_id"], details["name"], details["host"], ())
    code = await services.connected_apps.approve(
        session,
        user_id=user.id,
        workspace_id=data.workspace_id,
        client_id=client.id,
        name=client.label,
        can_write=details["write"] and not data.read_only,
        redirect_uri=details["redirect_uri"],
        code_challenge=details["code_challenge"],
    )
    return ConnectReply(redirect_to=reply_url(details["redirect_uri"], details["state"], code=code))


@router.get("/connected-apps", response_model=list[ConnectedAppOut])
async def list_connected_apps(
    workspace_id: int = Depends(get_current_workspace),
    user_id: int = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
):
    return [
        ConnectedAppOut(
            id=app.id,
            name=app.name,
            can_write=app.can_write,
            connected_by=username,
            connected_at=app.connected_at,
            last_used_at=app.last_used_at,
        )
        for app, username in await services.connected_apps.list_apps(session, user_id, workspace_id)
    ]


@router.delete("/connected-apps/{app_id}")
async def disconnect_app(
    app_id: int,
    workspace_id: int = Depends(get_current_workspace),
    user_id: int = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
):
    if not await services.connected_apps.disconnect(session, user_id, workspace_id, app_id):
        raise HTTPException(status_code=404, detail="Connected app not found")
    return {"message": "App disconnected"}
