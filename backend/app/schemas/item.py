from datetime import date, datetime
from enum import Enum
from typing import Annotated, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .attachment import AttachmentOut
from .loan import LoanOut
from .location import LocationBreadcrumb
from .tag import TagRef
from .training import TrainingRef

__all__ = [
    "ItemCreate",
    "ItemUpdate",
    "ItemOut",
    "ItemSort",
    "SearchClick",
    "SearchResult",
    "ItemCheckIn",
    "InventoryStats",
]


class ItemSort(str, Enum):
    # Best match first. Only means something with a search.
    relevance = "relevance"
    newest = "newest"
    updated = "updated"
    name = "name"
    quantity = "quantity"
    value = "value"


def _reject_non_http_scheme(value: Optional[str]) -> Optional[str]:
    """Only http(s) links are allowed. ItemDetailModal renders this
    unchanged as a plain `<a href>` - unlike text content, React does not
    sanitize attribute values, so an unvalidated javascript:/data: URL here
    would execute in the browser of any workspace member who clicks it."""
    if value and not value.lower().startswith(("http://", "https://")):
        raise ValueError("URL must start with http:// or https://")
    return value


def _blank_is_none(value):
    return None if value == "" else value


TrainingId = Annotated[int, Field(ge=1, le=2**31 - 1)]
ShortText = Annotated[str, Field(max_length=200)]


class ItemCreate(BaseModel):
    name: str
    description: Optional[str] = None
    # Free-text location names. Each is resolved (get-or-create) into the
    # normalized location hierarchy - callers don't need to know location IDs
    # to create an item, matching the old flat area/container/bin fields.
    area: Optional[str] = None
    container: Optional[str] = None
    bin: Optional[str] = None
    quantity: int = 1
    cost: float = 0.0
    url: Optional[str] = None
    tags: Optional[List[str]] = None
    brand: Optional[ShortText] = None
    model: Optional[ShortText] = None
    serial_number: Optional[ShortText] = None
    purchase_date: Optional[date] = None
    warranty_until: Optional[date] = None
    # The training people need before they can take it.
    training_id: Optional[TrainingId] = None

    _validate_url = field_validator("url")(_reject_non_http_scheme)
    _blank_dates = field_validator("purchase_date", "warranty_until", mode="before")(_blank_is_none)


class ItemUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    # Empty string clears that level of the location; None leaves it untouched.
    area: Optional[str] = None
    container: Optional[str] = None
    bin: Optional[str] = None
    quantity: Optional[int] = None
    cost: Optional[float] = None
    url: Optional[str] = None
    tags: Optional[List[str]] = None
    brand: Optional[ShortText] = None
    model: Optional[ShortText] = None
    serial_number: Optional[ShortText] = None
    # As with text, an empty string clears a date and None leaves it.
    purchase_date: Optional[Union[date, Literal[""]]] = None
    warranty_until: Optional[Union[date, Literal[""]]] = None
    # Likewise: "" means no training is needed.
    training_id: Optional[Union[TrainingId, Literal[""]]] = None

    _validate_url = field_validator("url")(_reject_non_http_scheme)


class ItemOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    quantity: int
    cost: float
    url: Optional[str] = None
    brand: Optional[str] = None
    model: Optional[str] = None
    serial_number: Optional[str] = None
    purchase_date: Optional[date] = None
    warranty_until: Optional[date] = None
    created_at: datetime
    updated_at: datetime
    location: Optional[LocationBreadcrumb] = None
    tags: List[TagRef] = []
    attachments: List[AttachmentOut] = []
    checked_out_at: Optional[datetime] = None
    # The area/container/bin the item was pulled from when checked out -
    # None whenever the item isn't currently checked out. check_in_item
    # defaults to this when the caller doesn't specify a destination.
    checked_out_from: Optional[LocationBreadcrumb] = None
    # Who has some or all of it, oldest first, and how many are left here.
    # checked_out_at is only set once none are.
    loans: List[LoanOut] = []
    available: int = 0
    # What people need before they can take it.
    training: Optional[TrainingRef] = None

    model_config = ConfigDict(from_attributes=True)


class ItemCheckIn(BaseModel):
    # All optional and independently overridable, same as ItemUpdate's
    # area/container/bin - any level left unset falls back to wherever the
    # item was checked out from, so an empty body just puts it back exactly
    # where it came from.
    area: Optional[str] = None
    container: Optional[str] = None
    bin: Optional[str] = None
    # Whose are back, when more than one loan is open, and how many of them.
    # Left out, it's the only loan there is, and all of it.
    loan_id: Optional[Annotated[int, Field(ge=1, le=2**31 - 1)]] = None
    quantity: Optional[Annotated[int, Field(ge=1, le=2**31 - 1)]] = None


class SearchResult(BaseModel):
    items: List[ItemOut]
    total: int
    # Send it to /search/clicks when someone opens one of these. Null when
    # search is local, which has no use for it.
    search_id: Optional[str] = None


class SearchClick(BaseModel):
    search_id: Annotated[str, Field(max_length=200)]
    item_id: Annotated[int, Field(ge=1, le=2**31 - 1)]


class InventoryStats(BaseModel):
    """Workspace-wide totals for the dashboard."""

    item_count: int
    total_quantity: int
    # Sum of quantity * cost, i.e. `cost` is treated as a per-unit price.
    total_value: float
    # Loans that haven't come back.
    checked_out_count: int
    # Items with no location that aren't checked out - i.e. never put away,
    # as opposed to deliberately in use.
    unplaced_count: int
