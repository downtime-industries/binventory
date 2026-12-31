import math
from typing import Optional

from fastapi import Depends, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..core import config
from ..database import get_session
from ..models import Desk
from ..services.keyless import RateLimiter

_requests = RateLimiter(60)


async def get_desk(
    authorization: Optional[str] = Header(None), session: AsyncSession = Depends(get_session)
) -> Desk:
    """The tablet that's asking. Its token opens only the routes that use this,
    and nothing else opens them."""
    scheme, _, token = (authorization or "").partition(" ")
    desk = None
    if scheme.lower() == "bearer" and token.startswith(services.desks.TOKEN_PREFIX):
        desk = await services.desks.find_desk(session, token)
    if desk is None:
        raise HTTPException(status_code=401, detail="This front desk has been turned off.")
    # SQLite reuses the ids of removed desks; created_at tells them apart.
    key = (desk.id, desk.created_at)
    wait = _requests.wait_seconds(key, config.API_REQUESTS_PER_MINUTE)
    if wait:
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Wait a moment, then try again.",
            headers={"Retry-After": str(math.ceil(wait))},
        )
    _requests.record(key)
    return desk
