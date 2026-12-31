from datetime import datetime
from typing import Annotated, Optional

from pydantic import BaseModel, ConfigDict, StringConstraints

from ..models.workspace import MembershipRole
from .auth import Token

__all__ = [
    "WorkspaceRef",
    "MembershipOut",
    "InviteCreate",
    "InviteOut",
    "InvitationPreview",
    "JoinLink",
    "JoinPreview",
    "JoinReply",
    "JoinRequest",
    "AcceptInviteRequest",
    "MemberOut",
    "MemberUpdate",
]

# What someone is called in a workspace. Blank goes back to their username.
MemberName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]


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
    name: Optional[MemberName] = None


class JoinLink(BaseModel):
    """Both empty while it's off. `qr` is an image, as a data: URL."""

    url: Optional[str] = None
    qr: Optional[str] = None


class JoinPreview(BaseModel):
    workspace_name: Optional[str]


class JoinRequest(BaseModel):
    # Whoever hands things out needs to know who has them.
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    # Only for someone who isn't signed in, to make their account.
    email: Annotated[str, StringConstraints(max_length=320)] = ""
    password: Annotated[str, StringConstraints(max_length=1000)] = ""


class JoinReply(Token):
    workspace_id: int


class MemberOut(BaseModel):
    user_id: int
    username: str
    email: Optional[str]
    name: Optional[str]
    role: MembershipRole


class MemberUpdate(BaseModel):
    name: Optional[MemberName] = None
    role: Optional[MembershipRole] = None
