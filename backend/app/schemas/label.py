from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ..models.location import LocationType

__all__ = ["ItemLabelTarget", "LabelItem", "LabelRequest", "LabelSettings", "LabelSheet", "LabelTarget"]


MAX_LABELS = 1000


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
    location_ids: list[int] = Field([], max_length=MAX_LABELS)
    item_ids: list[int] = Field([], max_length=MAX_LABELS)
    # The keys of SHEETS in services/labels_pdf.py.
    sheet: Literal["avery-5160", "avery-5163", "avery-5164", "avery-l7160"] = "avery-5163"
    # Labels already used on the first sheet.
    skip: int = Field(0, ge=0, lt=30)
    # Lines to cut along, for plain paper.
    outlines: bool = False

    @model_validator(mode="after")
    def _check_count(self):
        if not 1 <= len(self.location_ids) + len(self.item_ids) <= MAX_LABELS:
            raise ValueError(f"Choose between 1 and {MAX_LABELS} labels")
        return self


class LabelItem(BaseModel):
    """An item to choose a label for."""

    id: int
    name: str
    inside: str


class LabelTarget(BaseModel):
    id: int
    type: LocationType
    workspace_id: int


class ItemLabelTarget(BaseModel):
    id: int
    workspace_id: int
