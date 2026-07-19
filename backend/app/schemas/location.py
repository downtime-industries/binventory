from typing import Optional

from pydantic import BaseModel, ConfigDict

from ..models.location import LocationType

__all__ = [
    "LocationType",
    "LocationRef",
    "LocationBreadcrumb",
    "LocationSummary",
    "LocationCreate",
    "LocationUpdate",
]


class LocationRef(BaseModel):
    id: int
    name: str
    type: LocationType

    model_config = ConfigDict(from_attributes=True)


class LocationBreadcrumb(BaseModel):
    area: Optional[LocationRef] = None
    container: Optional[LocationRef] = None
    bin: Optional[LocationRef] = None


class LocationSummary(LocationRef):
    parent_id: Optional[int] = None
    parent_name: Optional[str] = None
    item_count: int = 0
    total_quantity: int = 0


class LocationCreate(BaseModel):
    name: str
    type: LocationType
    parent_id: Optional[int] = None


class LocationUpdate(BaseModel):
    name: Optional[str] = None
    parent_id: Optional[int] = None
