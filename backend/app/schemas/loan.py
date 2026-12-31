from datetime import date, datetime
from enum import Enum
from typing import Annotated, List, Optional

from pydantic import BaseModel, Field, StringConstraints

__all__ = ["ItemCheckOut", "LendingSettings", "LoanList", "LoanOut", "LoanStatus", "LoanUpdate"]


class LoanStatus(str, Enum):
    open = "open"
    overdue = "overdue"
    returned = "returned"
    all = "all"


class LoanOut(BaseModel):
    id: int
    # None once the item is deleted.
    item_id: Optional[int]
    item_name: str
    quantity: int
    borrower_user_id: Optional[int]
    borrower_name: Optional[str]
    taken_at: datetime
    due_on: Optional[date]
    returned_at: Optional[datetime]
    # True from the day after due_on, once that day is over everywhere.
    overdue: bool
    # Whether the caller is the borrower.
    mine: bool = False


class LoanList(BaseModel):
    loans: List[LoanOut]
    total: int


class ItemCheckOut(BaseModel):
    # A member's email or name links the loan to them; anything else is kept as
    # it is. Left out, it's whoever is asking.
    borrower: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]] = None
    # Left out, it's all that are left.
    quantity: Optional[Annotated[int, Field(ge=1, le=2**31 - 1)]] = None
    # Left out, it follows the workspace's loan_days. null means no due date.
    due_on: Optional[date] = None


class LoanUpdate(BaseModel):
    due_on: Optional[date]


class LendingSettings(BaseModel):
    # How long things are lent for. null means no due date unless one is given.
    loan_days: Optional[Annotated[int, Field(ge=1, le=365)]]
