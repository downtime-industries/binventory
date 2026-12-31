from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.admin import is_admin
from ..auth.oauth import get_current_user
from ..auth.workspace import get_current_workspace
from ..database import get_session
from ..schemas import EntitlementsOut, MembershipOut, MeOut

router = APIRouter()


@router.get("/me", response_model=MeOut)
async def get_me(
    session: AsyncSession = Depends(get_session),
    username: str = Depends(get_current_user),
):
    user = await services.workspaces.get_user_by_username(session, username)
    return MeOut(
        username=username,
        email=user.email if user else None,
        is_admin=is_admin(user),
        has_password=bool(user and user.password_hash),
        two_factor=bool(user and user.totp_secret),
        recovery_codes_left=services.security.recovery_codes_left(user),
    )


@router.get("/workspaces", response_model=list[MembershipOut])
async def list_my_workspaces(
    session: AsyncSession = Depends(get_session),
    username: str = Depends(get_current_user),
):
    """The workspaces the current user belongs to, so a client can discover
    which X-Workspace-Id to send on subsequent requests (auto-selecting when
    there's only one, per the frontend's WorkspaceContext)."""
    user = await services.workspaces.get_or_create_user(session, username)
    await services.workspaces.ensure_bootstrap_membership(session, user)
    return await services.workspaces.list_memberships(session, user.id)


@router.get("/entitlements", response_model=EntitlementsOut)
async def get_my_entitlements(
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    """What the current workspace is entitled to - always fully populated
    (unlimited defaults for self-hosted/unbilled workspaces), so the
    frontend never needs special-casing for "no plan assigned yet"."""
    effective = await services.entitlements.get_effective_entitlements(session, workspace_id)
    return EntitlementsOut(
        plan_name=effective.plan_name,
        max_members=effective.max_members,
        mcp_enabled=effective.mcp_enabled,
        storage_quota_bytes=effective.storage_quota_bytes,
        autofill_monthly_limit=effective.autofill_monthly_limit,
    )
