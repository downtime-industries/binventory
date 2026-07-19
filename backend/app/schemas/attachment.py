from datetime import datetime
from typing import Optional

from pydantic import BaseModel

__all__ = ["AttachmentOut"]


class AttachmentOut(BaseModel):
    id: int
    content_type: str
    size_bytes: int
    width: int
    height: int
    original_filename: Optional[str] = None
    created_at: datetime
    url: str
    thumbnail_url: str
