from datetime import datetime
from typing import Optional

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class Attachment(Base):
    """A photo attached to exactly one item or one location - never both,
    never neither (see the check constraint). Only ever referenced by id;
    `storage_key`/`thumbnail_storage_key` are opaque paths into whichever
    StorageBackend is configured (see app/storage/), not URLs - the
    canonical way to fetch the bytes is always
    GET /api/attachments/{id}/content, which re-checks workspace membership
    on every request.
    """

    __tablename__ = "attachments"
    __table_args__ = (
        CheckConstraint(
            "(item_id IS NOT NULL AND location_id IS NULL) OR (item_id IS NULL AND location_id IS NOT NULL)",
            name="ck_attachment_exactly_one_owner",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("items.id", ondelete="CASCADE"), nullable=True, index=True
    )
    location_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("locations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    storage_key: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    thumbnail_storage_key: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    content_type: Mapped[str] = mapped_column(String, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    original_filename: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    item: Mapped[Optional["Item"]] = relationship()  # noqa: F821
    location: Mapped[Optional["Location"]] = relationship()  # noqa: F821
