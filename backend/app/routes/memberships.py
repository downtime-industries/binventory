from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.oauth import create_session_token, get_current_user, get_current_user_optional
from ..auth.workspace import get_current_workspace, require_owner
from ..core.config import FRONTEND_URL
from ..database import get_session
from ..models import Membership
from ..schemas import (
    AcceptInviteRequest,
    InvitationPreview,
    InviteCreate,
    InviteOut,
    MemberOut,
    MemberUpdate,
    Token,
)
from ..services.entitlements import EntitlementLimitError
from ..services.workspaces import AuthError

router = APIRouter()


def _to_member_out(membership: Membership) -> MemberOut:
    user = membership.user
    return MemberOut(
        user_id=user.id, username=user.username, email=user.email, name=membership.name, role=membership.role
    )


@router.get("/members", response_model=list[MemberOut])
async def list_members(
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
    # A person, not a token: this is everyone's email address.
    _: str = Depends(get_current_user),
):
    memberships = await services.workspaces.list_members(session, workspace_id)
    return [_to_member_out(m) for m in memberships]


@router.patch("/members/{user_id}", response_model=MemberOut)
async def update_member(
    user_id: int,
    data: MemberUpdate,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(require_owner),
):
    try:
        membership = await services.workspaces.update_member(
            session, workspace_id, user_id, name=data.name, role=data.role
        )
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except EntitlementLimitError as exc:
        raise HTTPException(status_code=402, detail=str(exc))
    if membership is None:
        raise HTTPException(status_code=404, detail="Member not found")
    return _to_member_out(membership)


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

    account_exists = await services.workspaces.email_is_taken(session, invitation.email)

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
            await services.workspaces.accept_invitation_as_current_user(session, token, user, data.name)
        else:
            if not data.password:
                raise HTTPException(
                    status_code=400, detail="Log in first, or provide a password to create an account"
                )
            user = await services.workspaces.accept_invitation_as_new_user(session, token, data.password, data.name)
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except EntitlementLimitError as exc:
        raise HTTPException(status_code=402, detail=str(exc))

    return Token(access_token=create_session_token(user), token_type="bearer")
