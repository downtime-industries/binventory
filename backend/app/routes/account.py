import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.confirm import confirm_password, current_account
from ..database import get_session
from ..models import User
from ..schemas import AccountDeletion, AccountDeletionPreview

router = APIRouter()


@router.get("/me/deletion", response_model=AccountDeletionPreview)
async def preview_account_deletion(
    user: User = Depends(current_account), session: AsyncSession = Depends(get_session)
):
    """What deleting the account would take with it. Changes nothing."""
    return await services.account.preview_deletion(session, user)


def _confirm(user: User, data: AccountDeletion, request: Request) -> None:
    """A signed-in browser alone isn't enough to do this."""
    if user.password_hash:
        confirm_password(user, data.password, request)
    elif not secrets.compare_digest(data.username.strip().encode(), user.username.encode()):
        raise HTTPException(status_code=400, detail="That isn't your username.")


@router.post("/me/delete")
async def delete_account(
    data: AccountDeletion,
    request: Request,
    user: User = Depends(current_account),
    session: AsyncSession = Depends(get_session),
):
    """Deletes the account for good, along with workspaces nobody else is in."""
    _confirm(user, data, request)
    try:
        await services.account.delete_account(session, user)
    except services.account.LastOwnerError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except services.account.DeletionFailedError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {"message": "Account deleted"}
