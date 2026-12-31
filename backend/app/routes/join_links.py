from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.oauth import create_session_token, get_current_user_optional
from ..auth.two_factor import qr_image
from ..auth.workspace import require_owner
from ..core import config
from ..database import get_session
from ..schemas import JoinLink, JoinPreview, JoinReply, JoinRequest
from ..services.workspaces import AuthError

router = APIRouter()


def _to_link(token: Optional[str]) -> JoinLink:
    if token is None:
        return JoinLink()
    url = f"{config.FRONTEND_URL.rstrip('/')}/join/{token}"
    return JoinLink(url=url, qr=qr_image(url))


@router.get("/join-link", response_model=JoinLink)
async def get_join_link(session: AsyncSession = Depends(get_session), workspace_id: int = Depends(require_owner)):
    return _to_link(await services.join_links.get_token(session, workspace_id))


@router.post("/join-link", response_model=JoinLink)
async def renew_join_link(session: AsyncSession = Depends(get_session), workspace_id: int = Depends(require_owner)):
    """Turns it on, or replaces it so the old link stops working."""
    return _to_link(await services.join_links.renew(session, workspace_id))


@router.delete("/join-link", response_model=JoinLink)
async def turn_off_join_link(session: AsyncSession = Depends(get_session), workspace_id: int = Depends(require_owner)):
    await services.join_links.turn_off(session, workspace_id)
    return _to_link(None)


@router.get("/join/{token}", response_model=JoinPreview)
async def preview_join(token: str, session: AsyncSession = Depends(get_session)):
    """Public, so the page can say what they're joining before they sign in."""
    workspace = await services.join_links.find_workspace(session, token)
    if workspace is None:
        raise HTTPException(status_code=404, detail="This link has been turned off or replaced")
    # A new workspace is named after its owner's email address, which isn't for
    # everyone who passes a code on the wall.
    return JoinPreview(workspace_name=None if "@" in workspace.name else workspace.name)


@router.post("/join/{token}", response_model=JoinReply)
async def join(
    token: str,
    data: JoinRequest,
    session: AsyncSession = Depends(get_session),
    username: Optional[str] = Depends(get_current_user_optional),
):
    try:
        if username is not None:
            user = await services.workspaces.get_or_create_user(session, username)
            workspace = await services.join_links.join(session, token, user, data.name)
        elif not data.email:
            # They were signed in when the page opened.
            raise HTTPException(status_code=401, detail="Sign in again to join")
        else:
            workspace, user = await services.join_links.join_as_new_user(
                session, token, data.email, data.password, data.name
            )
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JoinReply(access_token=create_session_token(user), token_type="bearer", workspace_id=workspace.id)
