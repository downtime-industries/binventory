import enum
from typing import Optional

from sqlalchemy import Enum, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class LocationType(str, enum.Enum):
    area = "area"
    container = "container"
    bin = "bin"


# The parent type each location type is allowed to nest under. `None` in the
# value set means "no parent" (a root-level location of that type) is allowed.
ALLOWED_PARENT_TYPES: dict[LocationType, set[Optional["LocationType"]]] = {
    LocationType.area: {None},
    LocationType.container: {None, LocationType.area},
    LocationType.bin: {None, LocationType.container},
}


class Location(Base):
    """A node in the Area -> Container -> Bin storage hierarchy.

    Normalizing this into one self-referential table (instead of duplicating
    area/container/bin name strings on every item) means renaming a location
    updates every item under it at once, and same-named containers/bins in
    different areas no longer collide.
    """

    __tablename__ = "locations"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "parent_id", "type", "name", name="uq_location_workspace_parent_type_name"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    type: Mapped[LocationType] = mapped_column(Enum(LocationType), nullable=False, index=True)
    parent_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("locations.id", ondelete="CASCADE"), nullable=True, index=True
    )

    parent: Mapped[Optional["Location"]] = relationship(
        remote_side=[id], back_populates="children"
    )
    children: Mapped[list["Location"]] = relationship(
        back_populates="parent", cascade="all, delete-orphan"
    )
    items: Mapped[list["Item"]] = relationship(  # noqa: F821
        foreign_keys="[Item.location_id]", back_populates="location"
    )
