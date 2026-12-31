from dataclasses import dataclass
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Entitlements


@dataclass
class EffectiveEntitlements:
    """What get_effective_entitlements returns - identical shape whether or
    not a row exists, so callers never need to know the difference."""

    plan_name: str
    max_members: Optional[int]
    mcp_enabled: bool
    storage_quota_bytes: Optional[int]


UNLIMITED = EffectiveEntitlements(
    plan_name="self-hosted", max_members=None, mcp_enabled=True, storage_quota_bytes=None
)


class EntitlementLimitError(ValueError):
    """Raised when an action would exceed a workspace's plan entitlements
    (member cap, storage quota, MCP disabled). Same shape as AuthError/
    LocationError/AttachmentError - raised by whichever service owns the
    action being blocked, caught at the route layer as a 402."""


async def get_entitlements(session: AsyncSession, workspace_id: int) -> Optional[Entitlements]:
    stmt = select(Entitlements).where(Entitlements.workspace_id == workspace_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_effective_entitlements(session: AsyncSession, workspace_id: int) -> EffectiveEntitlements:
    """The one place "no row = unlimited" lives - every other caller
    (routes, future enforcement code) should go through this, never query
    the Entitlements table directly."""
    row = await get_entitlements(session, workspace_id)
    if row is None:
        return UNLIMITED
    return EffectiveEntitlements(
        plan_name=row.plan_name,
        max_members=row.max_members,
        mcp_enabled=row.mcp_enabled,
        storage_quota_bytes=row.storage_quota_bytes,
    )


async def get_plan_names(session: AsyncSession, workspace_ids: list[int]) -> dict[int, str]:
    """Many workspaces' plans in one query, for the admin page."""
    stmt = select(Entitlements.workspace_id, Entitlements.plan_name).where(
        Entitlements.workspace_id.in_(workspace_ids)
    )
    assigned = {workspace_id: plan_name for workspace_id, plan_name in await session.execute(stmt)}
    return {id: assigned.get(id, UNLIMITED.plan_name) for id in workspace_ids}


async def set_entitlements(
    session: AsyncSession,
    workspace_id: int,
    plan_name: str,
    max_members: Optional[int],
    mcp_enabled: bool,
    storage_quota_bytes: Optional[int],
) -> Entitlements:
    """Upsert - the control plane calls this every time a subscription is
    created/changed/canceled, always with the full resulting entitlement
    set (never a partial patch), so this never needs to reason about merging
    partial updates."""
    row = await get_entitlements(session, workspace_id)
    if row is None:
        row = Entitlements(workspace_id=workspace_id)
        session.add(row)

    row.plan_name = plan_name
    row.max_members = max_members
    row.mcp_enabled = mcp_enabled
    row.storage_quota_bytes = storage_quota_bytes

    await session.commit()
    await session.refresh(row)
    return row


async def clear_entitlements(session: AsyncSession, workspace_id: int) -> bool:
    """Deletes the row entirely - e.g. a subscription being fully canceled
    and the workspace falling back to whatever the free/unlimited default
    is, rather than being pinned to a stale plan_name forever."""
    row = await get_entitlements(session, workspace_id)
    if row is None:
        return False
    await session.delete(row)
    await session.commit()
    return True
