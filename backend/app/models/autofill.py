from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class AutofillUsage(Base):
    """How many links a workspace has autofilled in a calendar month (UTC)."""

    __tablename__ = "autofill_usage"

    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    month: Mapped[str] = mapped_column(String(7), primary_key=True)  # "2026-12"
    used: Mapped[int] = mapped_column(Integer, nullable=False)
    # Includes links that couldn't be read. Those are free, but still cost us
    # a page fetch.
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
