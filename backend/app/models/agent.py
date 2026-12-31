from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class WorkspaceClaim(Base):
    """Marks a workspace an agent started without an account ("keyless").

    Until someone claims it, the workspace has no members, is capped, and is
    deleted at expires_at. Claiming sets claimed_at and lifts both. A
    workspace with no row here was created the ordinary way.
    """

    __tablename__ = "workspace_claims"

    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    # Mixed into the claim link's signature, so the link can be rebuilt for
    # every reply without storing the link itself.
    nonce: Mapped[str] = mapped_column(String, nullable=False)
    client_name: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    claimed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    claimed_by_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class AgentEvent(Base):
    """Counts agent-originated signups. workspace_id is deliberately not a
    foreign key: these rows must outlive an expired workspace."""

    __tablename__ = "agent_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    # "keyless_start", "claim" or "expired"
    kind: Mapped[str] = mapped_column(String, nullable=False, index=True)
    workspace_id: Mapped[int] = mapped_column(Integer, nullable=False)
    client_name: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), index=True
    )
