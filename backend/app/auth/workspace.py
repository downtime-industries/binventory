from typing import Optional

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..database import get_session
from ..models import MembershipRole
from .oauth import get_current_user

_NOT_FOUND = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")


async def get_current_workspace(
    x_workspace_id: Optional[int] = Header(None, alias="X-Workspace-Id"),
    username: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> int:
    """Resolve which workspace this request is allowed to touch.

    Derived from (authenticated user) x (requested workspace) x (confirmed
    membership) - the client-supplied X-Workspace-Id is never trusted on its
    own. A workspace that exists but the caller isn't a member of produces
    the exact same 404 as a workspace that doesn't exist at all, so callers
    can never distinguish "not yours" from "doesn't exist".
    """
    user = await services.workspaces.get_or_create_user(session, username)
    await services.workspaces.ensure_bootstrap_membership(session, user)

    if x_workspace_id is None:
        # No workspace specified - fine as long as it's unambiguous (the
        # common case: self-hosted, or any user with just one membership).
        # A user who has accepted an invite to a second workspace (Phase 3)
        # has to say which one they mean - the frontend's workspace switcher
        # always sends the header once it knows about multiple memberships.
        memberships = await services.workspaces.list_memberships(session, user.id)
        if len(memberships) == 1:
            return memberships[0].workspace_id
        if not memberships:
            raise _NOT_FOUND
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Multiple workspaces available - specify the X-Workspace-Id header",
        )

    membership = await services.workspaces.get_membership(session, user.id, x_workspace_id)
    if membership is None:
        raise _NOT_FOUND

    return x_workspace_id


async def get_current_user_id(
    username: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> int:
    """The authenticated caller's user id - for callers that need to
    attribute data to a specific user (not just a workspace), like
    recording who most recently used a location."""
    user = await services.workspaces.get_or_create_user(session, username)
    return user.id


async def require_owner(
    workspace_id: int = Depends(get_current_workspace),
    username: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> int:
    """Like get_current_workspace, but additionally requires the caller to
    be that workspace's owner. Used for membership management (inviting,
    removing members) - a plain 403 is correct here (unlike the 404s above)
    since the caller already knows the workspace exists and that they're a
    member of it; they just lack this specific permission.
    """
    user = await services.workspaces.get_or_create_user(session, username)
    membership = await services.workspaces.get_membership(session, user.id, workspace_id)
    if membership is None or membership.role != MembershipRole.owner:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the workspace owner can do this",
        )
    return workspace_id
