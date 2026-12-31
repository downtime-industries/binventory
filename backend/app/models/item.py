from datetime import date, datetime
from typing import Optional

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base
from .tag import item_tags


class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    location_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    cost: Mapped[float] = mapped_column(Float, default=0.0)
    url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    brand: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    serial_number: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    purchase_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    warranty_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    # Set once every one of these is lent out. While some are still here the
    # item stays in its place, and only its loans say who has the rest.
    # Checked-out items have location_id cleared (they're "in use", not in
    # any bin) - checked_out_from_location_id remembers where they were
    # pulled from so check-in can default to putting them back there without
    # the caller needing to re-specify it.
    checked_out_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)
    checked_out_from_location_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("locations.id", ondelete="SET NULL"), nullable=True
    )
    # Only people who have done this training can take it.
    training_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("trainings.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    location: Mapped[Optional["Location"]] = relationship(  # noqa: F821
        foreign_keys=[location_id], back_populates="items"
    )
    checked_out_from_location: Mapped[Optional["Location"]] = relationship(  # noqa: F821
        foreign_keys=[checked_out_from_location_id]
    )
    training: Mapped[Optional["Training"]] = relationship()  # noqa: F821
    open_loans: Mapped[list["Loan"]] = relationship(  # noqa: F821
        primaryjoin="and_(Loan.item_id == Item.id, Loan.returned_at.is_(None))", order_by="Loan.id", viewonly=True
    )
    tags: Mapped[list["Tag"]] = relationship(secondary=item_tags, back_populates="items")  # noqa: F821
