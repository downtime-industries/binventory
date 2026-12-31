"""Keeps the hosted search index the same as the items table.

A change to an item queues it in the same transaction, and a background task
sends it a moment later. Every few hours all items are queued: that fills a new
index, catches anything missed, and refreshes the counts that change just by
time passing. What's unchanged isn't sent again.

Only what ranking needs is sent. Costs, serial numbers, links, photos, and the
names of people stay here.
"""

import asyncio
import hashlib
import json
import logging
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Iterable, Optional

from sqlalchemy import DateTime, delete, func, literal, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import Attachment, Item, Loan, Location, SearchDocument, SearchQuery
from . import relevan
from .search import other_names

logger = logging.getLogger(__name__)

POLL_SECONDS = 2
RETRY_SECONDS = 30
SWEEP_SECONDS = 6 * 60 * 60
BATCH = 200
MAX_DESCRIPTION_CHARS = 5000
ACTIVITY_WINDOW = timedelta(days=90)
KEEP_QUERIES = timedelta(days=7)


def document_id(item_id: int) -> str:
    return f"item-{item_id}"


# --- Queueing ---


def _insert(session: AsyncSession):
    dialect = postgresql if session.get_bind().dialect.name == "postgresql" else sqlite
    return dialect.insert(SearchDocument)


async def queue(session: AsyncSession, item_ids: Iterable[int]) -> None:
    """Adds to the caller's transaction. Doesn't commit."""
    if not relevan.enabled():
        return
    now, ids = datetime.utcnow(), sorted(set(item_ids))
    for start in range(0, len(ids), BATCH):
        rows = [{"item_id": i, "queued_at": now} for i in ids[start : start + BATCH]]
        stmt = _insert(session).values(rows)
        await session.execute(stmt.on_conflict_do_update(index_elements=["item_id"], set_={"queued_at": now}))


async def queue_places(session: AsyncSession, location_ids: Iterable[int]) -> None:
    """Everything kept in these places, including what's out of them."""
    if not relevan.enabled():
        return
    ids = set(location_ids)
    stmt = select(Item.id).where(Item.location_id.in_(ids) | Item.checked_out_from_location_id.in_(ids))
    await queue(session, (await session.scalars(stmt)).all())


async def _queue_all(session: AsyncSession, forget: bool) -> None:
    now = datetime.utcnow()
    if forget:
        await session.execute(update(SearchDocument).values(content_hash=None))
    # SQLite needs the WHERE to tell ON CONFLICT from a join.
    everything = select(Item.id, literal(now, DateTime())).where(Item.id > 0)
    stmt = _insert(session).from_select(["item_id", "queued_at"], everything)
    await session.execute(stmt.on_conflict_do_update(index_elements=["item_id"], set_={"queued_at": now}))
    await session.commit()


# --- What's sent ---


async def _load_places(session: AsyncSession, ids: set[int]) -> dict[int, Location]:
    """These places, and the ones they're in."""
    places: dict[int, Location] = {}
    while ids := ids - places.keys():
        for place in await session.scalars(select(Location).where(Location.id.in_(ids))):
            places[place.id] = place
        ids = {p.parent_id for p in places.values() if p.parent_id is not None}
    return places


def _date(value: Optional[datetime]) -> Optional[str]:
    return value and value.isoformat(timespec="seconds") + "Z"


async def build_documents(session: AsyncSession, item_ids: Iterable[int]) -> dict[int, dict]:
    ids = list(item_ids)
    stmt = select(Item).options(selectinload(Item.tags)).where(Item.id.in_(ids))
    items = (await session.scalars(stmt.execution_options(populate_existing=True))).all()
    places = await _load_places(
        session, {p for i in items if (p := i.location_id or i.checked_out_from_location_id) is not None}
    )
    with_photo = set(await session.scalars(select(Attachment.item_id).where(Attachment.item_id.in_(ids)).distinct()))
    out, last, recent = defaultdict(int), {}, {}
    for item_id, quantity in await session.execute(
        select(Loan.item_id, func.sum(Loan.quantity))
        .where(Loan.item_id.in_(ids), Loan.returned_at.is_(None))
        .group_by(Loan.item_id)
    ):
        out[item_id] = quantity
    for item_id, taken_at in await session.execute(
        select(Loan.item_id, func.max(Loan.taken_at)).where(Loan.item_id.in_(ids)).group_by(Loan.item_id)
    ):
        last[item_id] = taken_at
    for item_id, count in await session.execute(
        # A loan returned in parts is several rows with one taken_at.
        select(Loan.item_id, func.count(Loan.taken_at.distinct()))
        .where(Loan.item_id.in_(ids), Loan.taken_at >= datetime.utcnow() - ACTIVITY_WINDOW)
        .group_by(Loan.item_id)
    ):
        recent[item_id] = count

    documents = {}
    for item in items:
        levels, place = {}, places.get(item.location_id or item.checked_out_from_location_id)
        while place is not None:
            levels[place.type.value] = place.name
            place = places.get(place.parent_id)
        path = " > ".join(levels[level] for level in ("area", "container", "bin") if level in levels)
        tags = sorted(tag.name for tag in item.tags)
        content = {
            "workspace_id": str(item.workspace_id),
            "name": item.name,
            "description": (item.description or "")[:MAX_DESCRIPTION_CHARS],
            "also_called": other_names(" ".join([item.name, *tags])),
            "brand": item.brand,
            "model": item.model,
            "tags": tags,
            "tag_words": ", ".join(tags),
            "place": path,
            **levels,
            "available": max(0, item.quantity - out[item.id]),
            "checked_out": item.checked_out_at is not None,
            "has_photo": item.id in with_photo,
            "checkouts_90d": recent.get(item.id, 0),
            "last_checked_out_at": _date(last.get(item.id)),
            "created_at": _date(item.created_at),
            "updated_at": _date(item.updated_at),
        }
        documents[item.id] = {k: v for k, v in content.items() if v not in (None, "", [])}
    return documents


# --- Sending it ---


def _hash(index: str, content: dict) -> str:
    # With the index, so that pointing at another one sends everything again.
    return hashlib.sha256(json.dumps([index, content], sort_keys=True).encode()).hexdigest()


async def _put(documents: list[dict]) -> set[str]:
    """Returns the ids that were taken. One bad document refuses its whole
    batch, so then they go one by one."""
    try:
        await relevan.put_documents(documents)
        return {d["id"] for d in documents}
    except relevan.RelevanError as exc:
        if exc.status != 400:
            raise
        if len(documents) == 1:
            logger.error("The search index refused %s", documents[0]["id"])
            return set()
    taken = set()
    for document in documents:
        taken |= await _put([document])
    return taken


async def send_waiting(session_factory) -> int:
    """One batch. Returns how many items it dealt with."""
    async with session_factory() as session:
        gone = (
            await session.scalars(
                select(SearchDocument.item_id)
                .where(~select(Item.id).where(Item.id == SearchDocument.item_id).exists())
                .limit(BATCH)
            )
        ).all()
        waiting = (
            await session.execute(
                select(SearchDocument.item_id, SearchDocument.content_hash, SearchDocument.queued_at)
                .where(SearchDocument.queued_at.is_not(None), SearchDocument.item_id.not_in(gone))
                .order_by(SearchDocument.queued_at, SearchDocument.item_id)
                .limit(BATCH)
            )
        ).all()
        documents = await build_documents(session, [row.item_id for row in waiting]) if waiting else {}
        # Nothing is held open in the database while we wait for a reply.
        await session.commit()

        for item_id in gone:
            await relevan.delete_document(document_id(item_id))
            await session.execute(
                delete(SearchDocument).where(
                    SearchDocument.item_id == item_id,
                    ~select(Item.id).where(Item.id == item_id).exists(),
                )
            )
            await session.commit()
        if not waiting:
            return len(gone)

        index = await relevan.index_path()
        hashes = {item_id: _hash(index, content) for item_id, content in documents.items()}
        changed = [
            {"id": document_id(row.item_id), "content": documents[row.item_id]}
            for row in waiting
            if row.item_id in documents and hashes[row.item_id] != row.content_hash
        ]
        taken = await _put(changed) if changed else set()
        for row in waiting:
            values: dict = {}
            if document_id(row.item_id) in taken:
                values["content_hash"] = hashes[row.item_id]
            done = SearchDocument.item_id == row.item_id
            if values:
                await session.execute(update(SearchDocument).where(done).values(**values))
            # Unless it changed again in the meantime.
            await session.execute(
                update(SearchDocument).where(done, SearchDocument.queued_at == row.queued_at).values(queued_at=None)
            )
        await session.commit()
        return len(gone) + len(waiting)


async def sweep(session_factory) -> None:
    created = await relevan.prepare_index()
    async with session_factory() as session:
        await session.execute(delete(SearchQuery).where(SearchQuery.created_at < datetime.utcnow() - KEEP_QUERIES))
        await _queue_all(session, forget=created)


async def _run_forever(session_factory) -> None:
    next_sweep = 0.0
    while True:
        wait = POLL_SECONDS
        try:
            if time.monotonic() >= next_sweep:
                await sweep(session_factory)
                next_sweep = time.monotonic() + SWEEP_SECONDS
            if await send_waiting(session_factory) >= BATCH:
                wait = 0
        except Exception:
            logger.exception("Couldn't update the search index; trying again shortly")
            wait = RETRY_SECONDS
        await asyncio.sleep(wait)


@asynccontextmanager
async def sync_task(session_factory):
    task = asyncio.create_task(_run_forever(session_factory))
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await relevan.close()
