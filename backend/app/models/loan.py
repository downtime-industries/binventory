from datetime import date, datetime
from typing import Optional

from sqlalchemy import Date, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Loan(Base):
    """Some or all of one item, taken by one person, kept as history.

    Several can be open for an item at once. When some of a loan comes back,
    that part becomes a returned loan of its own. Names are copied here so the
    history still reads right once an item is deleted or someone leaves."""

    __tablename__ = "loans"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("items.id", ondelete="SET NULL"), nullable=True, index=True
    )
    item_name: Mapped[str] = mapped_column(String, nullable=False)
    quantity: Mapped[int] = mapped_column(nullable=False)
    # Set when the borrower has an account here. Someone without one is only a
    # name, and both are empty if nobody said who took it.
    borrower_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    borrower_name: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    taken_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    due_on: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    returned_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # When webhooks were told it's overdue, so they're told once.
    overdue_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
