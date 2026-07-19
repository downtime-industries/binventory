from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict

from ..models.workspace import MembershipRole

__all__ = [
    "WorkspaceRef",
    "MembershipOut",
    "InviteCreate",
    "InviteOut",
    "InvitationPreview",
    "AcceptInviteRequest",
    "MemberOut",
]


class WorkspaceRef(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class MembershipOut(BaseModel):
    workspace: WorkspaceRef
    role: MembershipRole

    model_config = ConfigDict(from_attributes=True)


class InviteCreate(BaseModel):
    email: str
    role: MembershipRole = MembershipRole.member


class InviteOut(BaseModel):
    token: str
    invite_url: str
    email: str
    role: MembershipRole
    expires_at: datetime


class InvitationPreview(BaseModel):
    workspace_name: str
    email: str
    role: MembershipRole
    valid: bool
    account_exists: bool


class AcceptInviteRequest(BaseModel):
    password: Optional[str] = None


class MemberOut(BaseModel):
    user_id: int
    username: str
    email: Optional[str]
    role: MembershipRole
