from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class RecentItemLocation(Base):
    """The last time a user resolved a given location while creating an
    item in a workspace - one row per (user, workspace, location), upserted
    on reuse rather than appended, so "5 most recent" is just an ORDER BY
    last_used_at DESC LIMIT 5 with no unbounded growth or dedup at read
    time. Powers the New Item form's recent area/container/bin suggestions.
    """

    __tablename__ = "recent_item_locations"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "workspace_id", "location_id", name="uq_recent_item_location_user_workspace_location"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    location_id: Mapped[int] = mapped_column(
        ForeignKey("locations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    last_used_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
