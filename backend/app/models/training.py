from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Training(Base):
    """Something people have to learn before they can take certain items."""

    __tablename__ = "trainings"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False)


class TrainedPerson(Base):
    """Someone who has done a training: a member, or a name without an
    account. It ends with their membership, or when the name is removed."""

    __tablename__ = "trained_people"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "workspace_id"], ["memberships.user_id", "memberships.workspace_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("training_id", "user_id"),
        UniqueConstraint("training_id", "person_id"),
        Index("ix_trained_people_member", "user_id", "workspace_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    training_id: Mapped[int] = mapped_column(ForeignKey("trainings.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[int] = mapped_column(nullable=False)
    # One or the other.
    user_id: Mapped[Optional[int]] = mapped_column(nullable=True)
    person_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("people.id", ondelete="CASCADE"), nullable=True, index=True
    )
    trained_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
