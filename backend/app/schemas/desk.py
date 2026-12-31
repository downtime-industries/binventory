from datetime import date, datetime
from typing import Annotated, List, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

__all__ = [
    "DeskCheckIn",
    "DeskCheckOut",
    "DeskCreate",
    "DeskCreated",
    "DeskInfo",
    "DeskItem",
    "DeskLoan",
    "DeskOut",
    "DeskPerson",
    "PersonCreate",
    "PersonOut",
]

_Id = Annotated[int, Field(ge=1, le=2**31 - 1)]
_Quantity = Annotated[int, Field(ge=1, le=2**31 - 1)]


class DeskCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class DeskOut(BaseModel):
    id: int
    name: str
    created_at: datetime
    last_used_at: Optional[datetime]

    model_config = ConfigDict(from_attributes=True)


class DeskCreated(DeskOut):
    # Both only ever shown once. `qr` is an image of the link, as a data: URL.
    url: str
    qr: str


class PersonCreate(BaseModel):
    # No "@", as names are shown to everyone at the desk.
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^@]*$")]


class PersonOut(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


# --- What the tablet itself sees ---


class DeskInfo(BaseModel):
    name: str
    workspace_name: Optional[str]


class DeskPerson(BaseModel):
    # "m1" for a member, "p1" for someone without an account.
    key: str
    name: str


class DeskLoan(BaseModel):
    id: int
    quantity: int
    borrower_name: Optional[str]
    due_on: Optional[date]


class DeskItem(BaseModel):
    id: int
    name: str
    # Where it's kept, like "Shop > Shelf 2", even while it's out.
    place: str
    quantity: int
    available: int
    loans: List[DeskLoan]
    # The training it takes to borrow it, if any.
    training: Optional[str]


class DeskCheckOut(BaseModel):
    person: Annotated[str, StringConstraints(pattern=r"^[mp][1-9]\d{0,8}$")]
    quantity: _Quantity = 1


class DeskCheckIn(BaseModel):
    loan_id: _Id
    quantity: Optional[_Quantity] = None
