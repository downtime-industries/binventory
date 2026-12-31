from typing import Optional

from pydantic import BaseModel

__all__ = ["AccountDeletion", "AccountDeletionPreview", "DeletedWorkspace"]


class DeletedWorkspace(BaseModel):
    name: str
    item_count: int
    # Null without a paid plan.
    paid_plan: Optional[str]


class AccountDeletionPreview(BaseModel):
    # Nobody else is in these, so they go with the account.
    deleted: list[DeletedWorkspace]
    # Shared with someone who can run them, so they stay.
    left: list[str]
    # Shared, with no other owner. Any of these stops the deletion.
    blocked: list[str]


class AccountDeletion(BaseModel):
    # One of the two: the password, or the username if there is no password.
    password: str = ""
    username: str = ""
