import math
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..core import config
from ..database import get_session
from ..models import MembershipRole
from ..services.keyless import RateLimiter
from .oauth import ApiKey, get_caller, get_current_user

_NOT_FOUND = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")

_key_requests = RateLimiter(60)


@dataclass(frozen=True)
class Access:
    """Who is asking, and what they may do in the workspace they asked for."""

    workspace_id: int
    # Both None for a token from the agent access page, which isn't a person.
    user_id: Optional[int] = None
    role: Optional[MembershipRole] = None

    @property
    def is_borrower(self) -> bool:
        return self.role == MembershipRole.borrower


async def _key_access(
    session: AsyncSession, key: ApiKey, request: Request, x_workspace_id: Optional[int]
) -> Access:
    if x_workspace_id not in (None, key.workspace_id):
        raise _NOT_FOUND
    # Checked every time, so that losing a plan or a claim takes effect at once.
    claim = await services.keyless.get_claim(session, key.workspace_id)
    if claim is not None and claim.claimed_at is None:
        raise HTTPException(status_code=403, detail="Claim this inventory first. Until then it only works over MCP.")
    effective = await services.entitlements.get_effective_entitlements(session, key.workspace_id)
    if not effective.mcp_enabled:
        raise HTTPException(status_code=402, detail="API access isn't included in this workspace's current plan.")
    if not key.can_write and request.method not in ("GET", "HEAD"):
        raise HTTPException(status_code=403, detail="This token is read-only.")
    wait = _key_requests.wait_seconds(key.id, config.API_REQUESTS_PER_MINUTE)
    if wait:
        raise HTTPException(
            status_code=429,
            detail=f"Too many requests: a token allows {config.API_REQUESTS_PER_MINUTE} a minute.",
            headers={"Retry-After": str(math.ceil(wait))},
        )
    _key_requests.record(key.id)
    return Access(workspace_id=key.workspace_id)


async def get_access(
    request: Request,
    x_workspace_id: Optional[int] = Header(None, alias="X-Workspace-Id"),
    caller: str | ApiKey = Depends(get_caller),
    session: AsyncSession = Depends(get_session),
) -> Access:
    """Resolve which workspace this request is allowed to touch.

    Derived from (authenticated user) x (requested workspace) x (confirmed
    membership) - the client-supplied X-Workspace-Id is never trusted on its
    own. A workspace that exists but the caller isn't a member of produces
    the exact same 404 as a workspace that doesn't exist at all, so callers
    can never distinguish "not yours" from "doesn't exist".

    This lets borrowers in. A route that uses it directly has to say what they
    may do; every other route uses get_current_workspace, which refuses them.
    """
    if isinstance(caller, ApiKey):
        return await _key_access(session, caller, request, x_workspace_id)

    user = await services.workspaces.get_or_create_user(session, caller)
    await services.workspaces.ensure_bootstrap_membership(session, user)

    if x_workspace_id is None:
        # No workspace specified - fine as long as it's unambiguous (the
        # common case: self-hosted, or any user with just one membership).
        # A user who has accepted an invite to a second workspace (Phase 3)
        # has to say which one they mean - the frontend's workspace switcher
        # always sends the header once it knows about multiple memberships.
        memberships = await services.workspaces.list_memberships(session, user.id)
        if not memberships:
            raise _NOT_FOUND
        if len(memberships) > 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Multiple workspaces available - specify the X-Workspace-Id header",
            )
        membership = memberships[0]
    else:
        membership = await services.workspaces.get_membership(session, user.id, x_workspace_id)
        if membership is None:
            raise _NOT_FOUND

    return Access(workspace_id=membership.workspace_id, user_id=user.id, role=membership.role)


async def get_current_workspace(access: Access = Depends(get_access)) -> int:
    """The workspace, for anyone who may see and change everything in it."""
    if access.is_borrower:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only browse and borrow here.")
    return access.workspace_id


async def get_current_user_id(
    username: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> int:
    """The authenticated caller's user id - for callers that need to
    attribute data to a specific user (not just a workspace), like
    recording who most recently used a location."""
    user = await services.workspaces.get_or_create_user(session, username)
    return user.id


async def require_owner(access: Access = Depends(get_access)) -> int:
    """Like get_current_workspace, but additionally requires the caller to
    be that workspace's owner. Used for membership management (inviting,
    removing members) - a plain 403 is correct here (unlike the 404s above)
    since the caller already knows the workspace exists and that they're a
    member of it; they just lack this specific permission. Tokens are
    refused too: one that could make more tokens would outlive being revoked.
    """
    if access.role != MembershipRole.owner:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the workspace owner can do this",
        )
    return access.workspace_id
