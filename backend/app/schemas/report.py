from datetime import date
from typing import Optional

from pydantic import BaseModel, Field

__all__ = ["ReportRequest", "ReportSummary"]


class ReportSummary(BaseModel):
    """What a report of the whole inventory would hold, and what's missing."""

    item_count: int
    total_cost: float
    without_cost: int
    without_photo: int
    without_serial_number: int
    # False when the workspace's plan leaves photos out of the report.
    photos_included: bool


class ReportRequest(BaseModel):
    # Printed at the top and not stored.
    prepared_for: Optional[str] = Field(None, max_length=200)
    address: Optional[str] = Field(None, max_length=300)
    policy_number: Optional[str] = Field(None, max_length=100)
    # Only this place and everything in it.
    location_id: Optional[int] = None
    # Leaves out items that cost less than this each.
    min_cost: Optional[float] = Field(None, ge=0, allow_inf_nan=False)
    photos: bool = True
    # The day where the person is, which can differ from the server's.
    today: Optional[date] = None
