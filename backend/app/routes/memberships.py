from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.oauth import ACCESS_TOKEN_EXPIRE_MINUTES, create_access_token, get_current_user, get_current_user_optional
from ..auth.workspace import get_current_workspace, require_owner
from ..core.config import FRONTEND_URL
from ..database import get_session
from ..schemas import (
    AcceptInviteRequest,
    InvitationPreview,
    InviteCreate,
    InviteOut,
    MemberOut,
    Token,
)
from ..services.entitlements import EntitlementLimitError
from ..services.workspaces import AuthError

router = APIRouter()


@router.get("/members", response_model=list[MemberOut])
async def list_members(
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    memberships = await services.workspaces.list_members(session, workspace_id)
    return [
        MemberOut(user_id=m.user_id, username=m.user.username, email=m.user.email, role=m.role)
        for m in memberships
    ]


@router.delete("/members/{user_id}")
async def remove_member(
    user_id: int,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(require_owner),
):
    try:
        removed = await services.workspaces.remove_member(session, workspace_id, user_id)
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not removed:
        raise HTTPException(status_code=404, detail="Member not found")
    return {"message": "Member removed"}


@router.post("/invitations", response_model=InviteOut)
async def create_invitation(
    data: InviteCreate,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(require_owner),
    username: str = Depends(get_current_user),
):
    inviter = await services.workspaces.get_or_create_user(session, username)
    try:
        invitation = await services.workspaces.create_invitation(
            session, workspace_id, inviter.id, data.email, data.role
        )
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except EntitlementLimitError as exc:
        raise HTTPException(status_code=402, detail=str(exc))

    return InviteOut(
        token=invitation.token,
        invite_url=f"{FRONTEND_URL}/invite/{invitation.token}",
        email=invitation.email,
        role=invitation.role,
        expires_at=invitation.expires_at,
    )


@router.get("/invitations/{token}", response_model=InvitationPreview)
async def preview_invitation(
    token: str,
    session: AsyncSession = Depends(get_session),
):
    """Public (no auth) - lets the accept-invite page show what the invite
    is for before the visitor logs in or creates an account."""
    invitation = await services.workspaces.get_invitation_by_token(session, token)
    if invitation is None:
        raise HTTPException(status_code=404, detail="Invitation not found")

    account_exists = await services.workspaces.get_user_by_email(session, invitation.email) is not None

    return InvitationPreview(
        workspace_name=invitation.workspace.name,
        email=invitation.email,
        role=invitation.role,
        valid=services.workspaces.invitation_is_valid(invitation),
        account_exists=account_exists,
    )


@router.post("/invitations/{token}/accept", response_model=Token)
async def accept_invitation(
    token: str,
    data: AcceptInviteRequest,
    session: AsyncSession = Depends(get_session),
    username: Optional[str] = Depends(get_current_user_optional),
):
    try:
        if username is not None:
            # Already logged in - just attach this account to the workspace.
            user = await services.workspaces.get_or_create_user(session, username)
            await services.workspaces.accept_invitation_as_current_user(session, token, user)
        else:
            if not data.password:
                raise HTTPException(
                    status_code=400, detail="Log in first, or provide a password to create an account"
                )
            user = await services.workspaces.accept_invitation_as_new_user(session, token, data.password)
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except EntitlementLimitError as exc:
        raise HTTPException(status_code=402, detail=str(exc))

    access_token = create_access_token(
        data={"sub": user.username}, expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    return Token(access_token=access_token, token_type="bearer")
