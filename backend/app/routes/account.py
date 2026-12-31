import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.oauth import API_TOKEN_USERNAME, get_current_user
from ..auth.password import verify_password
from ..auth.throttle import WINDOW_SECONDS, client_ip, login_throttle
from ..database import get_session
from ..models import User
from ..schemas import AccountDeletion, AccountDeletionPreview

router = APIRouter()


async def _current_account(
    username: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> User:
    if username == API_TOKEN_USERNAME:
        raise HTTPException(status_code=403, detail="The API token isn't a person's account.")
    return await services.workspaces.get_or_create_user(session, username)


@router.get("/me/deletion", response_model=AccountDeletionPreview)
async def preview_account_deletion(
    user: User = Depends(_current_account), session: AsyncSession = Depends(get_session)
):
    """What deleting the account would take with it. Changes nothing."""
    return await services.account.preview_deletion(session, user)


def _confirm(user: User, data: AccountDeletion, request: Request) -> None:
    """A signed-in browser alone isn't enough to do this. Never answers 401,
    which the app takes to mean the session ended."""
    if not user.password_hash:
        if not secrets.compare_digest(data.username.strip().encode(), user.username.encode()):
            raise HTTPException(status_code=400, detail="That isn't your username.")
        return
    ip = client_ip(request)
    # The same count as signing in, so this can't be used to guess passwords.
    if not login_throttle.attempt(user.username, ip):
        raise HTTPException(
            status_code=429,
            detail=f"Too many attempts. Wait {WINDOW_SECONDS // 60} minutes, then try again.",
            headers={"Retry-After": str(WINDOW_SECONDS)},
        )
    if not verify_password(data.password, user.password_hash):
        raise HTTPException(status_code=400, detail="That password isn't right.")
    login_throttle.succeeded(user.username, ip)


@router.post("/me/delete")
async def delete_account(
    data: AccountDeletion,
    request: Request,
    user: User = Depends(_current_account),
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
