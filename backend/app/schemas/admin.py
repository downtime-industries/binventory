from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel

__all__ = [
    "AdminAgentClient",
    "AdminAgentPeriod",
    "AdminDay",
    "AdminOverview",
    "AdminUser",
    "AdminUserList",
    "AdminWorkspace",
    "AdminWorkspaceList",
    "MeOut",
]


class MeOut(BaseModel):
    username: str
    email: Optional[str]
    is_admin: bool
    # False for accounts that only sign in with GitHub.
    has_password: bool
    two_factor: bool
    recovery_codes_left: int


class AdminDay(BaseModel):
    date: date  # UTC
    signups: int
    # Workspaces with an item added or last changed, or a photo added, on this
    # day. Only an item's latest change is stored, so older days read low.
    active_workspaces: int


class AdminAgentPeriod(BaseModel):
    days: int
    # Events that happened in the period.
    keyless_starts: int
    claims: int
    expired: int
    # Share of the inventories started in the period that have been claimed
    # since, so it can't pass 1. None when none were started.
    claim_rate: Optional[float]


class AdminAgentClient(BaseModel):
    name: Optional[str]
    keyless_starts: int


class AdminOverview(BaseModel):
    user_count: int
    workspace_count: int
    item_count: int
    storage_bytes: int
    days: list[AdminDay]
    agent_periods: list[AdminAgentPeriod]
    unclaimed_count: int
    agent_clients: list[AdminAgentClient]  # last 30 days


class AdminUser(BaseModel):
    id: int
    username: str
    email: Optional[str]
    created_at: datetime
    workspace_count: int
    sign_in: str  # "password" or "github"


class AdminUserList(BaseModel):
    users: list[AdminUser]
    total: int


class AdminWorkspace(BaseModel):
    id: int
    name: str
    owner: Optional[str]
    member_count: int
    item_count: int
    storage_bytes: int
    plan_name: str
    created_at: datetime
    last_activity_at: datetime
    unclaimed: bool
    expires_at: Optional[datetime]  # only while unclaimed


class AdminWorkspaceList(BaseModel):
    workspaces: list[AdminWorkspace]
    total: int
