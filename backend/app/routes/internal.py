"""The one thing the private billing control plane is allowed to call.
Nothing here is reachable by a normal user credential - see
auth/internal.py's require_internal_token. This repo never talks to
Stripe; the control plane owns that entirely and only ever tells Binventory
the *result* (a workspace's resulting entitlements), never anything
Stripe-specific (no price/product/customer IDs stored here).
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.internal import require_internal_token
from ..database import get_session
from ..schemas import EntitlementsOut, EntitlementsSet

router = APIRouter(dependencies=[Depends(require_internal_token)])


@router.put("/internal/workspaces/{workspace_id}/entitlements", response_model=EntitlementsOut)
async def set_workspace_entitlements(
    workspace_id: int,
    data: EntitlementsSet,
    session: AsyncSession = Depends(get_session),
):
    workspace = await services.workspaces.get_workspace(session, workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")

    row = await services.entitlements.set_entitlements(
        session,
        workspace_id,
        plan_name=data.plan_name,
        max_members=data.max_members,
        mcp_enabled=data.mcp_enabled,
        storage_quota_bytes=data.storage_quota_bytes,
        autofill_monthly_limit=data.autofill_monthly_limit,
    )
    return EntitlementsOut(
        plan_name=row.plan_name,
        max_members=row.max_members,
        mcp_enabled=row.mcp_enabled,
        storage_quota_bytes=row.storage_quota_bytes,
        autofill_monthly_limit=row.autofill_monthly_limit,
    )


@router.delete("/internal/workspaces/{workspace_id}/entitlements")
async def clear_workspace_entitlements(
    workspace_id: int,
    session: AsyncSession = Depends(get_session),
):
    """Fully cancels a workspace's entitlements - it falls back to the
    unlimited default rather than being pinned to a stale plan."""
    cleared = await services.entitlements.clear_entitlements(session, workspace_id)
    if not cleared:
        raise HTTPException(status_code=404, detail="No entitlements set for this workspace")
    return {"message": "Entitlements cleared"}
