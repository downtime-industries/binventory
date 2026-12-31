"""Asking a signed-in person to prove it's them before a serious change."""

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..database import get_session
from ..models import User
from .oauth import API_TOKEN_USERNAME, get_current_user
from .password import verify_password
from .throttle import WINDOW_SECONDS, client_ip, code_throttle, login_throttle


async def current_account(
    username: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> User:
    if username == API_TOKEN_USERNAME:
        raise HTTPException(status_code=403, detail="The API token isn't a person's account.")
    return await services.workspaces.get_or_create_user(session, username)


def too_many_attempts() -> HTTPException:
    return HTTPException(
        status_code=429,
        detail=f"Too many attempts. Wait {WINDOW_SECONDS // 60} minutes, then try again.",
        headers={"Retry-After": str(WINDOW_SECONDS)},
    )


def confirm_password(user: User, password: str, request: Request) -> None:
    """Never answers 401, which the app takes to mean the session ended."""
    if not user.password_hash:
        raise HTTPException(status_code=400, detail="This account signs in with GitHub and has no password.")
    ip = client_ip(request)
    # The same count as signing in, so this can't be used to guess passwords.
    if not login_throttle.attempt(user.username, ip):
        raise too_many_attempts()
    if not verify_password(password, user.password_hash):
        raise HTTPException(status_code=400, detail="That password isn't right.")
    login_throttle.succeeded(user.username, ip)


async def confirm_code(session: AsyncSession, user: User, code: str) -> bool:
    """Counted per account whatever the address, since six digits could be
    guessed from many. Only someone with the password gets this far, so
    strangers can't use it to lock the owner out."""
    if not code_throttle.attempt(user.username, user.username):
        raise too_many_attempts()
    if not await services.security.use_code(session, user, code):
        return False
    code_throttle.succeeded(user.username, user.username)
    return True
