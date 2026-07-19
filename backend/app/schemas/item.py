from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, field_validator

from .attachment import AttachmentOut
from .location import LocationBreadcrumb
from .tag import TagRef

__all__ = ["ItemCreate", "ItemUpdate", "ItemOut", "SearchResult"]


def _reject_non_http_scheme(value: Optional[str]) -> Optional[str]:
    """Only http(s) links are allowed. ItemDetailModal renders this
    unchanged as a plain `<a href>` - unlike text content, React does not
    sanitize attribute values, so an unvalidated javascript:/data: URL here
    would execute in the browser of any workspace member who clicks it."""
    if value and not value.lower().startswith(("http://", "https://")):
        raise ValueError("URL must start with http:// or https://")
    return value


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

    _validate_url = field_validator("url")(_reject_non_http_scheme)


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

    _validate_url = field_validator("url")(_reject_non_http_scheme)


class ItemOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    quantity: int
    cost: float
    url: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    location: Optional[LocationBreadcrumb] = None
    tags: List[TagRef] = []
    attachments: List[AttachmentOut] = []

    model_config = ConfigDict(from_attributes=True)


class SearchResult(BaseModel):
    items: List[ItemOut]
    total: int
