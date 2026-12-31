"""Inventories an agent starts without an account, and claiming them."""

import hashlib
import hmac
from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import FRONTEND_URL, SECRET_KEY
from ..models import WorkspaceClaim


class KeylessError(ValueError):
    """A keyless action was refused. The text is shown to the agent, so it
    says what to do next."""


def claim_token(claim: WorkspaceClaim) -> str:
    message = f"claim:{claim.workspace_id}:{claim.nonce}".encode()
    signature = hmac.new(SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()
    return f"{claim.workspace_id}.{signature}"


def claim_url(claim: WorkspaceClaim) -> str:
    return f"{FRONTEND_URL}/claim/{claim_token(claim)}"


def is_active(claim: WorkspaceClaim) -> bool:
    return claim.claimed_at is not None or claim.expires_at > datetime.utcnow()


async def get_claim(session: AsyncSession, workspace_id: int) -> Optional[WorkspaceClaim]:
    stmt = select(WorkspaceClaim).where(WorkspaceClaim.workspace_id == workspace_id)
    return (await session.execute(stmt)).scalar_one_or_none()


def handoff_message(claim: Optional[WorkspaceClaim]) -> Optional[str]:
    """What an agent should pass on to its user, or None once the inventory
    belongs to someone."""
    if claim is None or claim.claimed_at is not None:
        return None
    return (
        f"Tell your user: open {claim_url(claim)} to keep this inventory. "
        f"Unclaimed inventories are deleted on {claim.expires_at:%Y-%m-%d}."
    )
