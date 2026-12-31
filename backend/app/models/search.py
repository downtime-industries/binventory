from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class SearchDocument(Base):
    """What the hosted search index holds for one item, and whether it's out
    of date. Unused when search is local.

    item_id is deliberately not a foreign key: a row that outlives its item is
    how we know there's something to remove from the index, however the item
    was deleted."""

    __tablename__ = "search_documents"

    item_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    # Of what was last sent. Null if nothing was.
    content_hash: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    # Set while there may be something to send.
    queued_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)


class SearchQuery(Base):
    """A recent search, kept for a few days so that what someone does next can
    be reported as feedback on it. The words searched for aren't kept."""

    __tablename__ = "search_queries"
    __table_args__ = (Index("ix_search_queries_searcher", "workspace_id", "searcher", "created_at"),)

    # Relevan's id for it.
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    # Who asked, such as "user:12" (see services/item_search.py).
    searcher: Mapped[str] = mapped_column(String, nullable=False)
    session_id: Mapped[str] = mapped_column(String, nullable=False)
    # The items found, best first, separated by spaces.
    item_ids: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
