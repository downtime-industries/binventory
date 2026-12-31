from datetime import datetime
from typing import Annotated, List

from pydantic import BaseModel, ConfigDict, StringConstraints

__all__ = ["TrainedPersonOut", "TrainingCandidate", "TrainingName", "TrainingOut", "TrainingRef"]


class TrainingRef(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class TrainingName(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class TrainingCandidate(BaseModel):
    # "m1" for a member, "p1" for someone without an account.
    key: str
    name: str


class TrainedPersonOut(TrainingCandidate):
    trained_at: datetime


class TrainingOut(TrainingRef):
    # How many items need it.
    item_count: int
    people: List[TrainedPersonOut]
