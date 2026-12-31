from typing import Optional

from fastapi import Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..core import config
from ..database import get_session
from ..models import User
from .oauth import API_TOKEN_USERNAME, get_current_user_optional


def is_admin(user: Optional[User]) -> bool:
    """Matches the stored email only. Usernames are never compared: a GitHub
    login is chosen by its owner."""
    if user is None or user.username == API_TOKEN_USERNAME or not user.email:
        return False
    return user.email.lower() in config.ADMIN_EMAILS


async def require_admin(
    username: Optional[str] = Depends(get_current_user_optional),
    session: AsyncSession = Depends(get_session),
) -> User:
    """Everyone else gets the same 404 as a route that doesn't exist."""
    user = await services.workspaces.get_user_by_username(session, username) if username else None
    if not is_admin(user):
        raise HTTPException(status_code=404)
    return user
