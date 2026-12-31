from datetime import datetime
from typing import Optional

from pydantic import BaseModel

__all__ = ["ConnectApproval", "ConnectReply", "ConnectRequestOut", "ConnectedAppOut"]


class ConnectRequestOut(BaseModel):
    """What to show someone who is deciding whether to let an app in."""

    name: str
    # The site the app proved it belongs to. None means the name is only a claim.
    host: Optional[str]
    returns_to: str
    is_local: bool
    wants_write: bool
    cancel_url: str


class ConnectApproval(BaseModel):
    request: str
    workspace_id: int
    read_only: bool = False


class ConnectReply(BaseModel):
    redirect_to: str


class ConnectedAppOut(BaseModel):
    id: int
    name: str
    can_write: bool
    connected_by: str
    connected_at: datetime
    last_used_at: Optional[datetime]
