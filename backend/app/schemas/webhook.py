from datetime import datetime
from typing import Annotated, List, Literal, Optional

from pydantic import BaseModel, Field

__all__ = ["WebhookCreate", "WebhookCreated", "WebhookEvent", "WebhookOut", "WebhookTest"]

WebhookEvent = Literal[
    "item.created", "item.updated", "item.deleted", "item.checked_out", "item.returned", "item.overdue"
]


class WebhookCreate(BaseModel):
    url: Annotated[str, Field(max_length=2000)]
    events: Annotated[List[WebhookEvent], Field(min_length=1)]


class WebhookOut(BaseModel):
    id: int
    url: str
    events: List[str]
    created_at: datetime
    last_success_at: Optional[datetime]
    last_error: Optional[str]
    last_error_at: Optional[datetime]


class WebhookCreated(WebhookOut):
    """The only time the signing secret is shown."""

    secret: str


class WebhookTest(BaseModel):
    ok: bool
    error: Optional[str] = None
