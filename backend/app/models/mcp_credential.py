import enum
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Enum, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class MCPCredentialScope(str, enum.Enum):
    read_only = "read_only"
    read_write = "read_write"


class MCPCredential(Base):
    """A workspace-bound, revocable bearer token for MCP access - the Phase 5
    replacement for the single global MCP_WORKSPACE_ID/API_TOKEN stopgap.
    Only token_hash is stored (sha256 of the raw token); the raw value is
    shown to the owner exactly once, at creation time, like any API key."""

    __tablename__ = "mcp_credentials"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    token_hash: Mapped[str] = mapped_column(String, nullable=False, unique=True, index=True)
    token_prefix: Mapped[str] = mapped_column(String, nullable=False)
    scope: Mapped[MCPCredentialScope] = mapped_column(
        Enum(MCPCredentialScope), nullable=False, default=MCPCredentialScope.read_write
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
