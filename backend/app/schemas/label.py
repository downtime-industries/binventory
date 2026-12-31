from typing import Literal

from pydantic import BaseModel, Field

from ..models.location import LocationType

__all__ = ["LabelRequest", "LabelSettings", "LabelSheet", "LabelTarget"]


class LabelSheet(BaseModel):
    id: str
    name: str
    per_sheet: int


class LabelSettings(BaseModel):
    # Where the codes lead, and whether a phone could open it.
    address: str
    opens_on_phones: bool
    sheets: list[LabelSheet]


class LabelRequest(BaseModel):
    location_ids: list[int] = Field(min_length=1, max_length=1000)
    # The keys of SHEETS in services/labels_pdf.py.
    sheet: Literal["avery-5160", "avery-5163", "avery-5164", "avery-l7160"] = "avery-5163"
    # Labels already used on the first sheet.
    skip: int = Field(0, ge=0, lt=30)
    # Lines to cut along, for plain paper.
    outlines: bool = False


class LabelTarget(BaseModel):
    id: int
    type: LocationType
    workspace_id: int
