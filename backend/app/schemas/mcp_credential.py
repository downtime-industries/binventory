from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict

from ..models.mcp_credential import MCPCredentialScope

__all__ = [
    "MCPCredentialScope",
    "MCPCredentialCreate",
    "MCPCredentialOut",
    "MCPCredentialCreated",
]


class MCPCredentialCreate(BaseModel):
    name: str
    scope: MCPCredentialScope = MCPCredentialScope.read_write


class MCPCredentialOut(BaseModel):
    id: int
    name: str
    token_prefix: str
    scope: MCPCredentialScope
    created_at: datetime
    last_used_at: Optional[datetime]

    model_config = ConfigDict(from_attributes=True)


class MCPCredentialCreated(MCPCredentialOut):
    """Returned only from the create endpoint - the one and only time the
    raw token is ever available."""

    token: str
