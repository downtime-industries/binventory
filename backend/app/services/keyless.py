"""Inventories an agent starts without an account, and claiming them."""

import asyncio
import hashlib
import hmac
import logging
import math
import re
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import config
from ..core.config import FRONTEND_URL, SECRET_KEY
from ..models import (
    AgentEvent,
    Item,
    Location,
    MCPCredential,
    MCPCredentialScope,
    Membership,
    MembershipRole,
    Tag,
    User,
    Workspace,
    WorkspaceClaim,
)
from . import mcp_credentials

logger = logging.getLogger(__name__)

SWEEP_INTERVAL_SECONDS = 3600
PREVIEW_ITEMS = 5
MAX_NAME_LENGTH = 100
MAX_CLIENT_NAME_LENGTH = 60

# What an unclaimed inventory may write, in characters.
TEXT_LIMITS = {
    "name": 200,
    "description": 2000,
    "url": 2000,
    "brand": 200,
    "model": 200,
    "serial_number": 200,
    "location name": 200,
    "tag name": 60,
}
MAX_TAGS_PER_ITEM = 20


class KeylessError(ValueError):
    """A keyless action was refused. The text is shown to the agent, so it
    says what to do next."""


class ClaimExpiredError(KeylessError):
    pass


class ClaimTakenError(KeylessError):
    pass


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
    # Another session may have claimed it since this one last looked.
    stmt = stmt.execution_options(populate_existing=True)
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


# --- Rate limits ---
# In memory, which is enough because the app runs as a single process.


class RateLimiter:
    def __init__(self, period_seconds: float, max_keys: int = 10_000):
        self.period = period_seconds
        self.max_keys = max_keys
        self._hits: dict = {}

    def wait_seconds(self, key, limit: int) -> int:
        """Seconds until `key` may go again, or 0 if it may now."""
        if limit <= 0:
            return math.ceil(self.period)
        hits = self._hits.get(key, ())
        now = time.monotonic()
        while hits and hits[0] <= now - self.period:
            hits.popleft()
        if len(hits) < limit:
            return 0
        return max(1, math.ceil(hits[0] + self.period - now))

    def record(self, key) -> None:
        # Re-inserted at the end, so the first key is always the idlest.
        hits = self._hits.pop(key, None) or deque()
        hits.append(time.monotonic())
        self._hits[key] = hits
        if len(self._hits) > self.max_keys:
            del self._hits[next(iter(self._hits))]


_requests = RateLimiter(60)
_creations = RateLimiter(3600)
_ALL = "all"


def count_request(claim: Optional[WorkspaceClaim]) -> None:
    """Called once per tool call. Raises KeylessError over the limit."""
    if claim is None or claim.claimed_at is not None:
        return
    # SQLite reuses the ids of deleted workspaces; created_at tells them apart.
    key = (claim.workspace_id, claim.created_at)
    wait = _requests.wait_seconds(key, config.KEYLESS_REQUESTS_PER_MINUTE)
    if wait:
        raise KeylessError(
            f"Too many requests: an unclaimed inventory allows {config.KEYLESS_REQUESTS_PER_MINUTE} a minute. "
            f"Wait {wait} seconds, then repeat this call. Claiming the inventory lifts the limit: "
            f"ask your user to open {claim_url(claim)}"
        )
    _requests.record(key)


def _count_creation(ip: str) -> None:
    waits = [
        _creations.wait_seconds(("ip", ip), config.KEYLESS_CREATIONS_PER_IP_PER_HOUR),
        _creations.wait_seconds(_ALL, config.KEYLESS_CREATIONS_PER_HOUR),
    ]
    if any(waits):
        raise KeylessError(
            f"Too many inventories were started recently. Try again in {math.ceil(max(waits) / 60)} minutes. "
            "If you already have an inventory_key, keep using that one. Otherwise your user can "
            f"create an account at {FRONTEND_URL}/register and make a token on the Agent access page."
        )
    _creations.record(("ip", ip))
    _creations.record(_ALL)


# --- Starting an inventory ---


@dataclass
class StartedInventory:
    claim: WorkspaceClaim
    inventory_key: str


def _clean(value: Optional[str]) -> str:
    """One line, with no control or invisible formatting characters."""
    return " ".join("".join(c if c.isprintable() else " " for c in value or "").split())


async def create_inventory(
    session: AsyncSession, name: Optional[str], client_name: Optional[str], ip: str
) -> StartedInventory:
    if not config.KEYLESS_ENABLED:
        raise KeylessError(
            "This server doesn't allow starting an inventory without an account. Ask your user to sign in at "
            f"{FRONTEND_URL} and create a token on the Agent access page."
        )

    name = _clean(name) or "My inventory"
    if len(name) > MAX_NAME_LENGTH:
        raise KeylessError(f"That name is too long. Call again with a name of up to {MAX_NAME_LENGTH} characters.")
    client_name = _clean(client_name)[:MAX_CLIENT_NAME_LENGTH].strip() or None

    unclaimed = await session.scalar(
        select(func.count()).select_from(WorkspaceClaim).where(WorkspaceClaim.claimed_at.is_(None))
    )
    if unclaimed >= config.KEYLESS_MAX_UNCLAIMED:
        raise KeylessError(
            "No more inventories can be started without an account right now. Ask your user to create an "
            f"account at {FRONTEND_URL}/register, then make a token on the Agent access page."
        )
    _count_creation(ip)

    workspace = Workspace(name=name)
    session.add(workspace)
    await session.flush()

    now = datetime.utcnow()
    claim = WorkspaceClaim(
        workspace_id=workspace.id,
        nonce=secrets.token_urlsafe(24),
        client_name=client_name,
        created_at=now,
        expires_at=now + timedelta(days=config.KEYLESS_CLAIM_DAYS),
    )
    session.add(claim)
    _add_event(session, "keyless_start", workspace.id, client_name)
    # Commits, so all of the above lands together or not at all.
    _, key = await mcp_credentials.create_credential(
        session, workspace.id, f"Started by {client_name or 'an agent'}", MCPCredentialScope.read_write
    )
    return StartedInventory(claim=claim, inventory_key=key)


def _add_event(session: AsyncSession, kind: str, workspace_id: int, client_name: Optional[str]) -> None:
    session.add(
        AgentEvent(kind=kind, workspace_id=workspace_id, client_name=client_name, created_at=datetime.utcnow())
    )


# --- Caps ---


async def lock_workspace(session: AsyncSession, workspace_id: int) -> bool:
    """Makes claiming, expiring and adding to one inventory take turns.
    Returns False if the workspace is gone. Held until commit or rollback."""
    if session.get_bind().dialect.name == "postgresql":
        stmt = select(Workspace.id).where(Workspace.id == workspace_id).with_for_update()
        return (await session.execute(stmt)).scalar_one_or_none() is not None
    # SQLite has no row locks; any write takes the database's write lock.
    stmt = (
        update(Workspace)
        .where(Workspace.id == workspace_id)
        .values(name=Workspace.name)
        .execution_options(synchronize_session=False)
    )
    return (await session.execute(stmt)).rowcount == 1


def limits() -> dict:
    return {
        "items": config.KEYLESS_MAX_ITEMS,
        "locations": config.KEYLESS_MAX_LOCATIONS,
        "tags": config.KEYLESS_MAX_TAGS,
        "requests_per_minute": config.KEYLESS_REQUESTS_PER_MINUTE,
    }


def _check_texts(texts: dict) -> None:
    for field, value in texts.items():
        if value is None:
            continue
        if field == "tags":
            if len(value) > MAX_TAGS_PER_ITEM:
                raise KeylessError(
                    f"Too many tags: use up to {MAX_TAGS_PER_ITEM} per item until the inventory is claimed."
                )
        elif len(value) > TEXT_LIMITS[field]:
            raise KeylessError(
                f"That {field} is too long: shorten it to {TEXT_LIMITS[field]} characters and call again."
            )


async def check_capacity(
    session: AsyncSession,
    workspace_id: int,
    new_items: int = 0,
    new_locations: int = 0,
    new_tags: int = 0,
    texts: Optional[dict] = None,
) -> None:
    """Raises KeylessError if an unclaimed workspace has no room for this.
    Any other workspace costs one primary-key lookup."""
    claim = await get_claim(session, workspace_id)
    if claim is None or claim.claimed_at is not None:
        return

    _check_texts(texts or {})
    wanted = [
        (Item, new_items, config.KEYLESS_MAX_ITEMS, "items"),
        (Location, new_locations, config.KEYLESS_MAX_LOCATIONS, "locations"),
        (Tag, new_tags, config.KEYLESS_MAX_TAGS, "tags"),
    ]
    wanted = [w for w in wanted if w[1] > 0]
    if not wanted:
        return

    # Without this, simultaneous calls would each see room for one more.
    await lock_workspace(session, workspace_id)
    claim = await get_claim(session, workspace_id)
    if claim is None or claim.claimed_at is not None:
        return
    for model, adding, limit, noun in wanted:
        count = await session.scalar(
            select(func.count()).select_from(model).where(model.workspace_id == workspace_id)
        )
        if count + adding > limit:
            raise KeylessError(
                f"An unclaimed inventory holds up to {limit} {noun}, and this one has {count}. "
                f"Ask your user to claim it at {claim_url(claim)} to lift the limit, then try again."
            )


# --- Claiming ---


@dataclass
class ClaimPreview:
    # "valid", "claimed" or "expired"
    status: str
    expires_at: datetime
    # Left empty unless the link still works: a claimed inventory is private.
    inventory_name: Optional[str] = None
    item_count: int = 0
    item_names: tuple[str, ...] = ()


async def get_claim_by_token(session: AsyncSession, token: str) -> Optional[WorkspaceClaim]:
    match = re.fullmatch(r"([0-9]{1,10})\.[0-9a-f]{64}", token)
    # Postgres rejects anything larger than its integer type.
    if match is None or int(match[1]) > 2**31 - 1:
        return None
    claim = await get_claim(session, int(match[1]))
    if claim is None or not hmac.compare_digest(claim_token(claim), token):
        return None
    return claim


async def preview_claim(session: AsyncSession, claim: WorkspaceClaim) -> ClaimPreview:
    if claim.claimed_at is not None or not is_active(claim):
        status = "claimed" if claim.claimed_at is not None else "expired"
        return ClaimPreview(status=status, expires_at=claim.expires_at)

    in_workspace = Item.workspace_id == claim.workspace_id
    names = await session.scalars(select(Item.name).where(in_workspace).order_by(Item.id.desc()).limit(PREVIEW_ITEMS))
    return ClaimPreview(
        status="valid",
        expires_at=claim.expires_at,
        inventory_name=await session.scalar(select(Workspace.name).where(Workspace.id == claim.workspace_id)),
        item_count=await session.scalar(select(func.count()).select_from(Item).where(in_workspace)),
        item_names=tuple(names.all()),
    )


async def claim_inventory(
    session: AsyncSession, claim: WorkspaceClaim, user: User, keep_agent_access: bool = True
) -> None:
    """Makes `user` the owner. Doing it again as the same user changes nothing."""
    workspace_id = claim.workspace_id
    locked = await lock_workspace(session, workspace_id)
    claim = await get_claim(session, workspace_id) if locked else None
    if claim is None:
        raise ClaimExpiredError("This inventory has expired and was deleted.")

    membership = await session.get(Membership, (user.id, workspace_id), populate_existing=True)
    if claim.claimed_at is not None:
        if claim.claimed_by_user_id == user.id and membership is not None:
            return
        raise ClaimTakenError("Someone has already claimed this inventory. Ask its owner to invite you.")
    if not is_active(claim):
        raise ClaimExpiredError("This claim link has expired, so the inventory can't be kept any more.")

    claim.claimed_at = datetime.utcnow()
    claim.claimed_by_user_id = user.id
    session.add(Membership(user_id=user.id, workspace_id=workspace_id, role=MembershipRole.owner))
    if not keep_agent_access:
        await session.execute(delete(MCPCredential).where(MCPCredential.workspace_id == workspace_id))
    _add_event(session, "claim", workspace_id, claim.client_name)
    await session.commit()


# --- Expiry ---


async def _expire(session: AsyncSession, workspace_id: int, client_name: Optional[str]) -> bool:
    """Deletes one workspace, re-checking everything once nobody else can
    change it. Its contents go with it through ON DELETE CASCADE."""
    if not await lock_workspace(session, workspace_id):
        await session.rollback()
        return False
    stmt = (
        delete(Workspace)
        .where(
            Workspace.id == workspace_id,
            exists().where(
                WorkspaceClaim.workspace_id == Workspace.id,
                WorkspaceClaim.claimed_at.is_(None),
                WorkspaceClaim.expires_at <= datetime.utcnow(),
            ),
            ~exists().where(Membership.workspace_id == Workspace.id),
        )
        .execution_options(synchronize_session=False)
    )
    if (await session.execute(stmt)).rowcount != 1:
        await session.rollback()
        return False
    _add_event(session, "expired", workspace_id, client_name)
    await session.commit()
    return True


async def expire_unclaimed(session: AsyncSession) -> int:
    """Deletes every unclaimed workspace past its expiry. Returns how many."""
    stmt = select(WorkspaceClaim.workspace_id, WorkspaceClaim.client_name).where(
        WorkspaceClaim.claimed_at.is_(None), WorkspaceClaim.expires_at <= datetime.utcnow()
    )
    expired = 0
    for workspace_id, client_name in (await session.execute(stmt)).all():
        expired += await _expire(session, workspace_id, client_name)
    return expired


async def _expire_forever(session_factory) -> None:
    while True:
        try:
            async with session_factory() as session:
                count = await expire_unclaimed(session)
            if count:
                logger.info("Deleted %d unclaimed inventories", count)
        except Exception:
            logger.exception("Couldn't delete expired inventories; trying again later")
        await asyncio.sleep(SWEEP_INTERVAL_SECONDS)


@asynccontextmanager
async def expiry_task(session_factory):
    task = asyncio.create_task(_expire_forever(session_factory))
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
