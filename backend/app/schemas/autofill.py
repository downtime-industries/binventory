from typing import Optional

from pydantic import BaseModel, Field

__all__ = ["AutofillPhoto", "AutofillRequest", "AutofillResult", "AutofillStatus"]


class AutofillStatus(BaseModel):
    enabled: bool
    used: int
    # Per calendar month. None means no limit.
    limit: Optional[int]


class AutofillRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2000)


class AutofillPhoto(BaseModel):
    content_type: str
    data: str  # base64


class AutofillResult(BaseModel):
    """A suggestion for a new item. Nothing is saved until it's created."""

    url: str
    name: str
    description: Optional[str] = None
    brand: Optional[str] = None
    model: Optional[str] = None
    cost: Optional[float] = None
    tags: list[str] = []
    photo: Optional[AutofillPhoto] = None
