from typing import List

from pydantic import BaseModel

from .attachment import AttachmentOut
from .item import ItemOut
from .location import LocationBreadcrumb, LocationSummary

__all__ = ["LocationDetail", "TagDetail"]


class LocationDetail(LocationSummary):
    breadcrumb: LocationBreadcrumb
    children: List[LocationSummary] = []
    children_total: int = 0
    items: List[ItemOut] = []
    attachments: List[AttachmentOut] = []


class TagDetail(BaseModel):
    id: int
    name: str
    item_count: int = 0
    total_quantity: int = 0
    areas: List[LocationSummary] = []
    containers: List[LocationSummary] = []
    bins: List[LocationSummary] = []
    items: List[ItemOut] = []
