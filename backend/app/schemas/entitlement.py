from typing import Optional

from pydantic import BaseModel

__all__ = ["EntitlementsOut", "EntitlementsSet"]


class EntitlementsOut(BaseModel):
    """Always fully populated - "no entitlements assigned" and "explicitly
    unlimited" look identical to callers, which is the point."""

    plan_name: str
    max_members: Optional[int]
    mcp_enabled: bool
    storage_quota_bytes: Optional[int]
    autofill_monthly_limit: Optional[int]


class EntitlementsSet(BaseModel):
    """The internal API's write payload - always the full resulting set,
    never a partial patch (the control plane sends this fresh on every
    subscription created/updated event)."""

    plan_name: str
    max_members: Optional[int] = None
    mcp_enabled: bool = True
    storage_quota_bytes: Optional[int] = None
    autofill_monthly_limit: Optional[int] = None
