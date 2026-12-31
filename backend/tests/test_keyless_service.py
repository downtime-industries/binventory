"""Inventories started without an account: starting, caps, claiming, expiry."""

import asyncio
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core import config
from app.models import (
    AgentEvent,
    Item,
    Location,
    MCPCredential,
    MCPCredentialScope,
    Membership,
    MembershipRole,
    Tag,
    Workspace,
    WorkspaceClaim,
    item_tags,
)
from app.schemas import ItemCreate, ItemUpdate, LocationType
from app.services import items, keyless, locations, mcp_credentials, workspaces
from app.services.keyless import ClaimExpiredError, ClaimTakenError, KeylessError


@pytest.fixture(autouse=True)
def _enabled(monkeypatch):
    monkeypatch.setattr(config, "KEYLESS_ENABLED", True)
    monkeypatch.setattr(keyless, "_creations", keyless.RateLimiter(3600))
    monkeypatch.setattr(keyless, "_requests", keyless.RateLimiter(60))


@pytest.fixture
def new_session(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


async def _start(session, ip="192.0.2.1", name="Garage", client="Claude Code"):
    return await keyless.create_inventory(session, name, client, ip)


async def _count(session, model):
    return await session.scalar(select(func.count()).select_from(model))


async def _events(session):
    return list(await session.scalars(select(AgentEvent.kind).order_by(AgentEvent.id)))


async def _make_expired(session, claim):
    claim.expires_at = datetime.utcnow() - timedelta(seconds=1)
    await session.commit()


# --- Starting ---


async def test_start_gives_a_working_key_and_a_week(session):
    started = await _start(session, name="  My\n garage\u202e ", client="Claude Code")
    credential = await mcp_credentials.get_credential_by_token(session, started.inventory_key)
    assert credential.workspace_id == started.claim.workspace_id
    assert credential.scope == MCPCredentialScope.read_write
    assert credential.name == "Started by Claude Code"
    assert (await session.get(Workspace, credential.workspace_id)).name == "My garage"
    assert timedelta(days=6, hours=23) < started.claim.expires_at - datetime.utcnow() <= timedelta(days=7)
    assert await _count(session, Membership) == 0
    assert await _events(session) == ["keyless_start"]


async def test_start_needs_the_setting(session, monkeypatch):
    monkeypatch.setattr(config, "KEYLESS_ENABLED", False)
    with pytest.raises(KeylessError, match="without an account"):
        await _start(session)
    assert await _count(session, Workspace) == 0


async def test_start_limits(session, monkeypatch):
    monkeypatch.setattr(config, "KEYLESS_CREATIONS_PER_IP_PER_HOUR", 5)
    for _ in range(5):
        await _start(session, ip="192.0.2.1")
    with pytest.raises(KeylessError, match="Try again in 60 minutes"):
        await _start(session, ip="192.0.2.1")
    await _start(session, ip="192.0.2.2")

    monkeypatch.setattr(config, "KEYLESS_CREATIONS_PER_HOUR", 6)
    with pytest.raises(KeylessError, match="started recently"):
        await _start(session, ip="192.0.2.3")

    monkeypatch.setattr(config, "KEYLESS_MAX_UNCLAIMED", 6)
    with pytest.raises(KeylessError, match="create an account"):
        await _start(session, ip="192.0.2.4")
    assert await _count(session, Workspace) == 6


async def test_rate_limiter_recovers_and_stays_small(monkeypatch):
    now = 1000.0
    monkeypatch.setattr(keyless.time, "monotonic", lambda: now)
    limiter = keyless.RateLimiter(60, max_keys=3)
    limiter.record("a")
    now += 20
    assert limiter.wait_seconds("a", 1) == 40
    assert limiter.wait_seconds("a", 2) == 0
    now += 40
    assert limiter.wait_seconds("a", 1) == 0
    assert limiter.wait_seconds("never seen", 0) == 60
    for key in "bcdef":
        limiter.record(key)
    assert len(limiter._hits) == 3


async def test_request_limit_applies_until_claimed(session, monkeypatch):
    monkeypatch.setattr(config, "KEYLESS_REQUESTS_PER_MINUTE", 2)
    started = await _start(session)
    keyless.count_request(started.claim)
    keyless.count_request(started.claim)
    with pytest.raises(KeylessError, match=r"Wait \d+ seconds.*/claim/"):
        keyless.count_request(started.claim)
    keyless.count_request((await _start(session)).claim)

    user = await workspaces.get_or_create_user(session, "owner")
    await keyless.claim_inventory(session, started.claim, user)
    for _ in range(5):
        keyless.count_request(started.claim)


# --- Caps ---


async def test_item_and_location_caps(session, monkeypatch):
    monkeypatch.setattr(config, "KEYLESS_MAX_ITEMS", 2)
    monkeypatch.setattr(config, "KEYLESS_MAX_LOCATIONS", 2)
    started = await _start(session)
    ws = started.claim.workspace_id

    first = await items.create_item(session, ws, ItemCreate(name="a", area="Garage", container="Shelf"))
    with pytest.raises(KeylessError, match="up to 2 locations"):
        await items.create_item(session, ws, ItemCreate(name="b", area="Attic"))
    await session.rollback()
    with pytest.raises(KeylessError, match="up to 2 locations"):
        await locations.create_location(session, ws, "Attic", LocationType.area, None)
    await session.rollback()
    with pytest.raises(KeylessError, match="up to 2 locations"):
        await items.update_item(session, ws, first.id, ItemUpdate(bin="New"))
    await session.rollback()

    # Using a place that exists is still fine.
    await items.create_item(session, ws, ItemCreate(name="b", area="Garage"))
    with pytest.raises(KeylessError, match="up to 2 items.*claim"):
        await items.create_item(session, ws, ItemCreate(name="c", area="Attic"))
    await session.rollback()
    assert (await _count(session, Item), await _count(session, Location)) == (2, 2)

    user = await workspaces.get_or_create_user(session, "owner")
    await keyless.claim_inventory(session, await keyless.get_claim(session, ws), user)
    await items.create_item(session, ws, ItemCreate(name="c" * 500, area="Attic"))


async def test_ordinary_workspaces_have_no_caps(session, workspace_id, monkeypatch):
    monkeypatch.setattr(config, "KEYLESS_MAX_ITEMS", 0)
    monkeypatch.setattr(config, "KEYLESS_MAX_LOCATIONS", 0)
    await items.create_item(session, workspace_id, ItemCreate(name="x" * 5000, area="Garage", tags=["t"]))


@pytest.mark.parametrize(
    "data",
    [
        {"name": "x" * 201},
        {"name": "x", "description": "x" * 2001},
        {"name": "x", "url": "https://" + "x" * 2000},
        {"name": "x", "area": "x" * 201},
        {"name": "x", "tags": ["x" * 61]},
        {"name": "x", "tags": [str(n) for n in range(21)]},
    ],
)
async def test_text_limits(session, data):
    ws = (await _start(session)).claim.workspace_id
    item = await items.create_item(session, ws, ItemCreate(name="ok"))
    with pytest.raises(KeylessError, match="too (long|many)|Too many"):
        await items.create_item(session, ws, ItemCreate(**data))
    await session.rollback()
    with pytest.raises(KeylessError, match="too (long|many)|Too many"):
        await items.update_item(session, ws, item.id, ItemUpdate(**data))


async def test_replacing_tags_cannot_grow_without_end(session, monkeypatch):
    monkeypatch.setattr(config, "KEYLESS_MAX_TAGS", 2)
    ws = (await _start(session)).claim.workspace_id
    item = await items.create_item(session, ws, ItemCreate(name="x", tags=["a", "b"]))
    with pytest.raises(KeylessError, match="up to 2 tags"):
        await items.update_item(session, ws, item.id, ItemUpdate(tags=["c"]))


async def test_simultaneous_adds_cannot_pass_the_cap(session, new_session, monkeypatch):
    monkeypatch.setattr(config, "KEYLESS_MAX_ITEMS", 3)
    ws = (await _start(session)).claim.workspace_id

    async def add(n):
        async with new_session() as s:
            await items.create_item(s, ws, ItemCreate(name=str(n)))

    results = await asyncio.gather(*(add(n) for n in range(8)), return_exceptions=True)
    assert sum(r is None for r in results) == 3
    assert all(r is None or isinstance(r, KeylessError) for r in results)
    assert await _count(session, Item) == 3


# --- Claiming ---


async def test_bad_tokens_find_nothing(session):
    a, b = (await _start(session)).claim, (await _start(session)).claim
    good = keyless.claim_token(a)
    assert (await keyless.get_claim_by_token(session, good)).workspace_id == a.workspace_id
    swapped = f"{b.workspace_id}.{good.split('.')[1]}"
    huge = "9999999999." + "a" * 64
    for bad in ["", ".", "x", "1", good[:-1], good + "\n", swapped, huge, "٣." + "a" * 64, good.upper(), "\x00"]:
        assert await keyless.get_claim_by_token(session, bad) is None, bad


async def test_claim_makes_an_owner_once(session):
    started = await _start(session)
    ws = started.claim.workspace_id
    owner = await workspaces.get_or_create_user(session, "owner")
    other = await workspaces.get_or_create_user(session, "other")
    owner_id = owner.id

    await keyless.claim_inventory(session, started.claim, owner)
    await keyless.claim_inventory(session, started.claim, owner)
    with pytest.raises(ClaimTakenError):
        await keyless.claim_inventory(session, await keyless.get_claim(session, ws), other)

    members = (await session.execute(select(Membership.user_id, Membership.role))).all()
    assert members == [(owner_id, MembershipRole.owner)]
    assert (await keyless.get_claim(session, ws)).claimed_by_user_id == owner_id
    assert await mcp_credentials.get_credential_by_token(session, started.inventory_key) is not None
    assert await _events(session) == ["keyless_start", "claim"]


async def test_claim_can_end_agent_access(session, workspace_id):
    _, unrelated = await mcp_credentials.create_credential(session, workspace_id, "x", MCPCredentialScope.read_only)
    started = await _start(session)
    user = await workspaces.get_or_create_user(session, "owner")
    await keyless.claim_inventory(session, started.claim, user, keep_agent_access=False)
    assert await mcp_credentials.get_credential_by_token(session, started.inventory_key) is None
    assert await mcp_credentials.get_credential_by_token(session, unrelated) is not None


async def test_expired_claim_is_refused(session):
    started = await _start(session)
    await _make_expired(session, started.claim)
    user = await workspaces.get_or_create_user(session, "owner")
    with pytest.raises(ClaimExpiredError):
        await keyless.claim_inventory(session, started.claim, user)
    assert await _count(session, Membership) == 0


async def test_only_one_of_two_simultaneous_claims_wins(session, new_session):
    for n in range(5):
        started = await _start(session, ip=f"192.0.2.{n}")
        ws = started.claim.workspace_id
        users = [(await workspaces.get_or_create_user(session, f"{n}-{who}")) for who in "ab"]

        async def claim(user):
            async with new_session() as s:
                await keyless.claim_inventory(s, await keyless.get_claim(s, ws), user)

        results = await asyncio.gather(*(claim(u) for u in users), return_exceptions=True)
        assert sorted(type(r).__name__ for r in results) == ["ClaimTakenError", "NoneType"]
        assert await session.scalar(select(func.count()).where(Membership.workspace_id == ws)) == 1


# --- Expiry ---


async def test_expiry_removes_everything(session, workspace_id):
    await items.create_item(session, workspace_id, ItemCreate(name="Kept drill", area="Shed", tags=["tool"]))
    started = await _start(session)
    ws = started.claim.workspace_id
    data = ItemCreate(name="Doomed drill", area="Garage", container="Shelf", bin="Bin", tags=["tool"])
    item = await items.create_item(session, ws, data)
    await items.check_out_item(session, ws, item.id)
    await items.create_item(session, ws, data)
    await _make_expired(session, started.claim)

    assert await keyless.expire_unclaimed(session) == 1

    assert await session.scalar(select(func.count()).where(Workspace.id == ws)) == 0
    for model in (Item, Location, Tag, MCPCredential, WorkspaceClaim):
        assert await session.scalar(select(func.count()).where(model.workspace_id == ws)) == 0, model
    assert await _count(session, item_tags) == 1
    assert len(await items._fts_match_ids(session, "drill")) == 1
    assert await items._fts_match_ids(session, "doomed") == set()
    if session.get_bind().dialect.name == "sqlite":
        # Raises if the index disagrees with the items table.
        await session.execute(text("INSERT INTO items_fts(items_fts, rank) VALUES ('integrity-check', 1)"))
    assert await _events(session) == ["keyless_start", "expired"]
    assert await keyless.expire_unclaimed(session) == 0


async def test_expiry_spares_everything_else(session, workspace_id):
    """`workspace_id` has no claim row and no members."""
    user = await workspaces.get_or_create_user(session, "someone")
    unexpired = (await _start(session)).claim
    claimed = (await _start(session)).claim
    await keyless.claim_inventory(session, claimed, user)
    has_member = (await _start(session)).claim
    session.add(Membership(user_id=user.id, workspace_id=has_member.workspace_id))
    await _make_expired(session, await keyless.get_claim(session, claimed.workspace_id))
    await _make_expired(session, has_member)

    ids = [workspace_id, unexpired.workspace_id, claimed.workspace_id, has_member.workspace_id]
    assert await keyless.expire_unclaimed(session) == 0
    # Even if one of them were picked by mistake.
    for ws in ids:
        assert await keyless._expire(session, ws, None) is False
    assert await _count(session, Workspace) == 4


@pytest.mark.parametrize("round", range(4))
async def test_claim_and_expiry_cannot_both_happen(session, new_session, monkeypatch, round):
    """The claim arrives just in time and the sweep just after, together."""
    started = await _start(session)
    ws = started.claim.workspace_id
    user = await workspaces.get_or_create_user(session, "owner")
    await _make_expired(session, started.claim)
    monkeypatch.setattr(keyless, "is_active", lambda claim: True)

    async def claim():
        async with new_session() as s:
            await keyless.claim_inventory(s, started.claim, user)

    async def sweep():
        async with new_session() as s:
            return await keyless._expire(s, ws, None)

    calls = [claim(), sweep()] if round % 2 else [sweep(), claim()]
    results = await asyncio.gather(*calls, return_exceptions=True)
    claimed, swept = results if round % 2 else reversed(results)
    alive = await session.scalar(select(func.count()).where(Workspace.id == ws))
    if claimed is None:
        assert (swept, alive) == (False, 1)
    else:
        assert isinstance(claimed, ClaimExpiredError) and (swept, alive) == (True, 0)


async def test_sweep_waits_for_a_claim_in_progress(session, new_session):
    started = await _start(session)
    ws = started.claim.workspace_id
    user = await workspaces.get_or_create_user(session, "owner")
    await _make_expired(session, started.claim)

    async with new_session() as claiming, new_session() as sweeping:
        assert await keyless._lock_workspace(claiming, ws)
        sweep = asyncio.create_task(keyless._expire(sweeping, ws, None))
        await asyncio.sleep(0.3)
        assert not sweep.done()
        claim = await keyless.get_claim(claiming, ws)
        claim.claimed_at = datetime.utcnow()
        claiming.add(Membership(user_id=user.id, workspace_id=ws, role=MembershipRole.owner))
        await claiming.commit()
        assert await sweep is False
    assert await session.scalar(select(func.count()).where(Workspace.id == ws)) == 1


async def test_expiry_task_runs_and_stops(session, new_session):
    started = await _start(session)
    await _make_expired(session, started.claim)
    async with keyless.expiry_task(new_session):
        for _ in range(100):
            await asyncio.sleep(0.02)
            if await _count(session, Workspace) == 0:
                break
        running = [t for t in asyncio.all_tasks() if "_expire_forever" in repr(t)]
        assert len(running) == 1
    assert running[0].cancelled()
    assert await _count(session, Workspace) == 0
