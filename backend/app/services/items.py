from datetime import date, datetime
from typing import Optional

from sqlalchemy import and_, case, func, or_, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import Item, Loan, Location, LocationType, Tag, Training, item_tags
from ..schemas import InventoryStats, ItemCreate, ItemOut, ItemSort, ItemUpdate, TagRef, TrainingRef
from . import item_search, keyless, lending, search_index, trainings, webhooks
from .attachments import delete_files, list_attachments_for_item, to_attachment_out
from .locations import (
    get_breadcrumb,
    get_descendant_ids,
    list_locations,
    record_recent_location,
    resolve_location_chain,
)
from .tags import get_or_create_tag, get_tag_by_name


# id is always the final tiebreaker so pagination stays stable.
_SORT_ORDER = {
    ItemSort.newest: (Item.id.desc(),),
    ItemSort.updated: (Item.updated_at.desc(), Item.id.desc()),
    ItemSort.name: (func.lower(Item.name), Item.id),
    ItemSort.quantity: (Item.quantity.desc(), Item.id.desc()),
    ItemSort.value: ((Item.quantity * Item.cost).desc(), Item.id.desc()),
}


def _relevance_order(search: str, ranking: Optional[item_search.Ranking]):
    order = [case((func.lower(Item.serial_number) == search.lower(), 0), else_=1)]
    if ranking and ranking.ids:
        positions = {item_id: position for position, item_id in enumerate(ranking.ids)}
        order.append(case(positions, value=Item.id, else_=len(positions)))
    order.append(
        case((Item.name.ilike(search), 0), (Item.name.ilike(f"{search}%"), 1), (Item.name.ilike(f"%{search}%"), 2), else_=3)
    )
    return *order, Item.id.desc()


class ItemError(ValueError):
    pass


def _item_query(workspace_id: int):
    return (
        select(Item)
        .options(
            selectinload(Item.location),
            selectinload(Item.checked_out_from_location),
            selectinload(Item.tags),
            selectinload(Item.open_loans),
            selectinload(Item.training),
        )
        .where(Item.workspace_id == workspace_id)
    )


async def _fetch_item(session: AsyncSession, workspace_id: int, item_id: int) -> Optional[Item]:
    stmt = _item_query(workspace_id).where(Item.id == item_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def _lock_item(session: AsyncSession, workspace_id: int, item_id: int) -> Optional[Item]:
    """For changes that depend on how many are lent out, so that two people
    can't both take the last one. Writing to the row first holds off any other
    such change until this one commits, on SQLite as well as Postgres."""
    stmt = update(Item).where(Item.id == item_id, Item.workspace_id == workspace_id).values(quantity=Item.quantity)
    await session.execute(stmt.execution_options(synchronize_session=False))
    stmt = _item_query(workspace_id).where(Item.id == item_id).execution_options(populate_existing=True)
    return (await session.execute(stmt)).scalar_one_or_none()


def _lent(loans: list[Loan]) -> int:
    return sum(loan.quantity for loan in loans if loan.returned_at is None)


def _available(item: Item, loans: list[Loan]) -> int:
    return max(0, item.quantity - _lent(loans))


def _settle(item: Item, loans: list[Loan]) -> None:
    """Takes the item out of its place once all of it is lent, and puts it back
    there as soon as some of it isn't."""
    if _lent(loans) and not _available(item, loans):
        if item.checked_out_at is None:
            item.checked_out_from_location = item.location
            item.location = None
            item.checked_out_at = datetime.utcnow()
    elif item.checked_out_at is not None:
        _put_in(item, item.checked_out_from_location)


def _put_in(item: Item, location: Optional[Location]) -> None:
    # Assigning the relationships (not just the ids) keeps the already-loaded
    # attributes right for to_item_out.
    item.location = location
    item.checked_out_from_location = None
    item.checked_out_at = None


async def to_item_out(session: AsyncSession, item: Item) -> ItemOut:
    breadcrumb = await get_breadcrumb(session, item.location)
    checked_out_from = await get_breadcrumb(session, item.checked_out_from_location)
    attachments = await list_attachments_for_item(session, item.workspace_id, item.id)
    return ItemOut(
        id=item.id,
        name=item.name,
        description=item.description,
        quantity=item.quantity,
        cost=item.cost,
        url=item.url,
        brand=item.brand,
        model=item.model,
        serial_number=item.serial_number,
        purchase_date=item.purchase_date,
        warranty_until=item.warranty_until,
        created_at=item.created_at,
        updated_at=item.updated_at,
        location=breadcrumb,
        tags=[TagRef.model_validate(t) for t in item.tags],
        attachments=[to_attachment_out(a) for a in attachments],
        checked_out_at=item.checked_out_at,
        checked_out_from=checked_out_from,
        loans=[lending.to_loan_out(loan) for loan in item.open_loans],
        available=_available(item, item.open_loans),
        training=TrainingRef.model_validate(item.training) if item.training else None,
    )


def _is_postgres(session: AsyncSession) -> bool:
    return session.get_bind().dialect.name == "postgresql"


async def _fts_match_ids(session: AsyncSession, query: str) -> set[int]:
    """Raw full-text-search id matches, independent of workspace.

    On SQLite this hits the items_fts virtual table (rowid = items.id); on
    Postgres it hits the generated `search_vector` tsvector column on items
    directly. Neither carries a workspace_id filter of its own (the FTS5
    table structurally can't), so callers must intersect with a
    workspace-scoped items query before using these ids - see
    _search_item_ids below, which is the only caller.
    """
    if _is_postgres(session):
        # websearch_to_tsquery tolerates arbitrary user input (quotes,
        # punctuation, stray operators) without raising, unlike FTS5 MATCH.
        rows = await session.execute(
            text("SELECT id FROM items WHERE search_vector @@ websearch_to_tsquery('english', :q)"),
            {"q": query},
        )
        return {row[0] for row in rows.all()}

    try:
        rows = await session.execute(
            text("SELECT rowid FROM items_fts WHERE items_fts MATCH :q"), {"q": query}
        )
        return {row[0] for row in rows.all()}
    except OperationalError:
        # Invalid FTS5 query syntax (stray quotes/operators) - fall back to no FTS matches.
        await session.rollback()
        return set()


async def _search_item_ids(session: AsyncSession, workspace_id: int, search: str) -> set[int]:
    candidate_ids = await _fts_match_ids(session, search)

    like = f"%{search}%"

    # Full-text search only matches whole words and gives up on punctuation,
    # so "rasp" or "CM5 (16GB)" would otherwise miss an obvious name match.
    name_rows = await session.execute(
        select(Item.id).where(
            Item.workspace_id == workspace_id,
            or_(
                *(c.ilike(like) for c in (Item.name, Item.brand, Item.model, Item.serial_number))
            ),
        )
    )
    candidate_ids.update(row[0] for row in name_rows.all())

    loc_rows = await session.execute(
        select(Location.id).where(Location.workspace_id == workspace_id, Location.name.ilike(like))
    )
    for (loc_id,) in loc_rows.all():
        descendant_ids = await get_descendant_ids(session, workspace_id, loc_id)
        item_rows = await session.execute(
            select(Item.id).where(Item.workspace_id == workspace_id, Item.location_id.in_(descendant_ids))
        )
        candidate_ids.update(row[0] for row in item_rows.all())

    tag_rows = await session.execute(
        select(Item.id)
        .join(item_tags, item_tags.c.item_id == Item.id)
        .join(Tag, Tag.id == item_tags.c.tag_id)
        .where(Item.workspace_id == workspace_id, Tag.workspace_id == workspace_id, Tag.name.ilike(like))
    )
    candidate_ids.update(row[0] for row in tag_rows.all())

    if not candidate_ids:
        return set()

    # The FTS matches above may include ids from other workspaces (FTS5 has
    # no workspace concept) - this is the one place that actually enforces
    # isolation on the combined result.
    scoped_rows = await session.execute(
        select(Item.id).where(Item.workspace_id == workspace_id, Item.id.in_(candidate_ids))
    )
    return {row[0] for row in scoped_rows.all()}


async def list_items(
    session: AsyncSession,
    workspace_id: int,
    search: Optional[str] = None,
    location_id: Optional[int] = None,
    tag: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
    unplaced: bool = False,
    sort: Optional[ItemSort] = None,
    ranking: Optional[item_search.Ranking] = None,
) -> tuple[list[ItemOut], int]:
    """Without a sort, the best match comes first in a search, and the newest
    otherwise. `ranking` is what hosted search made of the same search. It adds
    to what we find ourselves, which has what it was never sent (serial
    numbers) or hasn't been sent yet."""
    stmt = _item_query(workspace_id)

    if location_id is not None:
        descendant_ids = await get_descendant_ids(session, workspace_id, location_id)
        if not descendant_ids:
            return [], 0
        stmt = stmt.where(Item.location_id.in_(descendant_ids))

    if unplaced:
        stmt = stmt.where(Item.location_id.is_(None), Item.checked_out_at.is_(None))

    if tag:
        tag_row = await get_tag_by_name(session, workspace_id, tag)
        if tag_row is None:
            return [], 0
        stmt = stmt.join(item_tags, item_tags.c.item_id == Item.id).where(
            item_tags.c.tag_id == tag_row.id
        )

    if search:
        ids = await _search_item_ids(session, workspace_id, search)
        ids.update(ranking.ids if ranking else ())
        if not ids:
            return [], 0
        stmt = stmt.where(Item.id.in_(ids))

    count_stmt = select(func.count()).select_from(stmt.with_only_columns(Item.id).subquery())
    total = (await session.execute(count_stmt)).scalar_one()

    if search and sort in (None, ItemSort.relevance):
        order = _relevance_order(search, ranking)
    else:
        order = _SORT_ORDER.get(sort, _SORT_ORDER[ItemSort.newest])
    stmt = stmt.order_by(*order).offset(skip).limit(limit)
    items = (await session.execute(stmt)).scalars().unique().all()

    return [await to_item_out(session, item) for item in items], total


async def get_inventory_stats(session: AsyncSession, workspace_id: int) -> InventoryStats:
    unplaced = and_(Item.location_id.is_(None), Item.checked_out_at.is_(None))
    row = (
        await session.execute(
            select(
                func.count(Item.id).label("item_count"),
                func.coalesce(func.sum(Item.quantity), 0).label("total_quantity"),
                func.coalesce(func.sum(Item.quantity * Item.cost), 0.0).label("total_value"),
                func.coalesce(func.sum(case((unplaced, 1), else_=0)), 0).label("unplaced_count"),
            ).where(Item.workspace_id == workspace_id)
        )
    ).one()
    out = await lending.count_open_loans(session, workspace_id)
    return InventoryStats(**row._mapping, checked_out_count=out)


async def get_item(session: AsyncSession, workspace_id: int, item_id: int) -> Optional[ItemOut]:
    item = await _fetch_item(session, workspace_id, item_id)
    if item is None:
        return None
    return await to_item_out(session, item)


def _texts(data: ItemCreate | ItemUpdate) -> dict:
    fields = ("name", "description", "url", "tags", "brand", "model", "serial_number")
    return {field: getattr(data, field) for field in fields}


async def _training(session: AsyncSession, workspace_id: int, training_id: Optional[int]) -> Optional[Training]:
    if not training_id:
        return None
    training = await trainings.get_training(session, workspace_id, training_id)
    if training is None:
        raise ItemError("That training doesn't exist any more")
    return training


async def create_item(
    session: AsyncSession,
    workspace_id: int,
    data: ItemCreate,
    user_id: Optional[int] = None,
    commit: bool = True,
) -> ItemOut:
    await keyless.check_capacity(session, workspace_id, new_items=1, texts=_texts(data))
    training = await _training(session, workspace_id, data.training_id)
    location = await resolve_location_chain(session, workspace_id, data.area, data.container, data.bin)

    tags = []
    for tag_name in data.tags or []:
        tags.append(await get_or_create_tag(session, workspace_id, tag_name))

    # Passing location/tags/training in the constructor (rather than assigning after
    # flush) keeps those relationship attributes populated in-memory, so
    # to_item_out can read them straight away without an async lazy-load.
    item = Item(
        workspace_id=workspace_id,
        name=data.name,
        description=data.description,
        location=location,
        quantity=data.quantity,
        cost=data.cost,
        url=data.url,
        brand=data.brand,
        model=data.model,
        serial_number=data.serial_number,
        purchase_date=data.purchase_date,
        warranty_until=data.warranty_until,
        tags=tags,
        training=training,
    )
    session.add(item)

    # user_id is only known for the authenticated web form flow (see the
    # /items route) - callers like the MCP server that create items without
    # a specific attributable user simply skip recent-location tracking.
    if location is not None and user_id is not None:
        await record_recent_location(session, user_id, workspace_id, location.id)

    # A bulk import adds many items and commits once, so it's all or nothing.
    return await _save(session, item, "item.created", commit=commit)


async def _save(
    session: AsyncSession, item: Item, event: str, loan: Optional[Loan] = None, commit: bool = True
) -> ItemOut:
    """Writes the item, and tells the workspace's webhooks, together."""
    await session.flush()
    # `updated_at` is a server-side onupdate value - SQLAlchemy expires it
    # after the UPDATE flush, so it must be re-fetched with an explicit
    # (awaited) refresh rather than touched via implicit lazy-load.
    await session.refresh(item, attribute_names=["updated_at", "open_loans"])
    out = await to_item_out(session, item)
    await webhooks.queue(session, item.workspace_id, event, out, loan and lending.to_loan_out(loan))
    await search_index.queue(session, [item.id])
    if commit:
        await session.commit()
    return out


def _override_name(new_value: Optional[str], current_ref) -> Optional[str]:
    """Any explicitly-passed value wins; otherwise fall back to whatever
    that level already was. Shared by update_item and check_in_item, whose
    area/container/bin args have identical "unset = leave as-is" semantics."""
    value = new_value if new_value is not None else (current_ref.name if current_ref else None)
    return value or None


async def update_item(
    session: AsyncSession, workspace_id: int, item_id: int, data: ItemUpdate
) -> Optional[ItemOut]:
    item = await _lock_item(session, workspace_id, item_id)
    if item is None:
        return None
    loans = await lending.get_open_loans(session, workspace_id, item_id)
    moving = data.area is not None or data.container is not None or data.bin is not None
    if data.quantity is not None and data.quantity != item.quantity and data.quantity < _lent(loans):
        raise ItemError(f"{_lent(loans)} of these are checked out, so there can't be fewer than that")
    if moving and item.checked_out_at is not None and len(loans) > 1:
        raise ItemError("These are checked out by more than one person. Check them in first.")
    await keyless.check_capacity(session, workspace_id, texts=_texts(data))

    if data.name is not None:
        item.name = data.name
    if data.description is not None:
        item.description = data.description
    if data.quantity is not None:
        item.quantity = data.quantity
    if data.cost is not None:
        item.cost = data.cost
    if data.url is not None:
        item.url = data.url
    for field in ("brand", "model", "serial_number", "purchase_date", "warranty_until"):
        value = getattr(data, field)
        if value is not None:
            setattr(item, field, value or None)
    if data.training_id is not None:
        item.training = await _training(session, workspace_id, data.training_id or None)

    ended = None
    if moving:
        # A checked-out item has no current location - fall back to where it
        # was checked out from instead, so e.g. passing just bin="Bin 5" to
        # edit a checked-out item's destination keeps its recorded
        # area/container rather than dropping them.
        current = await get_breadcrumb(session, item.location or item.checked_out_from_location)

        area_name = _override_name(data.area, current.area if current else None)
        container_name = _override_name(data.container, current.container if current else None)
        bin_name = _override_name(data.bin, current.bin if current else None)

        new_location = await resolve_location_chain(session, workspace_id, area_name, container_name, bin_name)
        if item.checked_out_at is not None:
            # Explicitly (re)assigning a location is itself a check-in - an
            # item can't simultaneously have a real location and be "out".
            for loan in loans:
                ended = lending.end_loan(session, item, loan)
        _put_in(item, new_location)
    _settle(item, loans)

    if data.tags is not None:
        item.tags.clear()
        for tag_name in data.tags:
            tag = await get_or_create_tag(session, workspace_id, tag_name)
            item.tags.append(tag)

    return await _save(session, item, "item.returned" if ended else "item.updated", ended)


async def check_out_item(
    session: AsyncSession,
    workspace_id: int,
    item_id: int,
    borrower: lending.Borrower = lending.Borrower(),
    due_on: Optional[date] = None,
    quantity: Optional[int] = None,
) -> Optional[ItemOut]:
    """Lend out some of an item, or all that's left. Once none are left it's
    taken out of its place, remembering exactly where that was (any level -
    area, container, or bin) so check_in_item can put it back there."""
    lending.check_due_on(due_on)
    item = await _lock_item(session, workspace_id, item_id)
    if item is None:
        return None
    loans = await lending.get_open_loans(session, workspace_id, item_id)
    available = _available(item, loans)
    if not available:
        raise ItemError("Item is already checked out" if loans else "There are none left to check out")
    if quantity is not None and quantity > available:
        raise ItemError(f"There {'is' if available == 1 else 'are'} only {available} left")

    try:
        await trainings.check(session, item.training, borrower)
    except trainings.TrainingError as exc:
        raise ItemError(str(exc))

    loan = lending.start_loan(session, item, borrower, due_on, quantity or available)
    _settle(item, [*loans, loan])
    return await _save(session, item, "item.checked_out", loan)


async def check_in_item(
    session: AsyncSession,
    workspace_id: int,
    item_id: int,
    area: Optional[str] = None,
    container: Optional[str] = None,
    bin: Optional[str] = None,
    only_from_user_id: Optional[int] = None,
    loan_id: Optional[int] = None,
    quantity: Optional[int] = None,
) -> Optional[ItemOut]:
    """Return a loan of this item, or `quantity` of it. area/container/bin each
    independently default to the level it was checked out from, so an
    all-omitted call puts it back exactly where it came from. With
    only_from_user_id, that person has to be the one who has it."""
    item = await _lock_item(session, workspace_id, item_id)
    if item is None:
        return None
    loans = await lending.get_open_loans(session, workspace_id, item_id)
    if not loans:
        raise ItemError("Item is not checked out")
    theirs = [loan for loan in loans if only_from_user_id in (None, loan.borrower_user_id)]
    if not theirs or (loan_id in {loan.id for loan in loans} - {loan.id for loan in theirs}):
        raise ItemError("Someone else has this item, so they need to return it")
    if loan_id is not None:
        theirs = [loan for loan in theirs if loan.id == loan_id]
        if not theirs:
            raise ItemError("That has already been returned")
    elif len(theirs) > 1:
        raise ItemError("This was checked out more than once. Say which loan_id is back")
    [loan] = theirs
    if quantity is not None and quantity > loan.quantity:
        raise ItemError(f"Only {loan.quantity} of these were out")

    if area is not None or container is not None or bin is not None:
        if item.checked_out_at is None:
            raise ItemError("Some of these are still in their place, so the rest go back there too")
        origin = await get_breadcrumb(session, item.checked_out_from_location)
        area_name = _override_name(area, origin.area if origin else None)
        container_name = _override_name(container, origin.container if origin else None)
        bin_name = _override_name(bin, origin.bin if origin else None)
        _put_in(item, await resolve_location_chain(session, workspace_id, area_name, container_name, bin_name))

    ended = lending.end_loan(session, item, loan, quantity)
    _settle(item, loans)
    return await _save(session, item, "item.returned", ended)


async def list_checked_out_items(
    session: AsyncSession, workspace_id: int, user_id: Optional[int] = None
) -> list[ItemOut]:
    """Everything with some or all of it out, or only what one person has."""
    out = select(Loan.item_id, func.max(Loan.id).label("latest")).where(
        Loan.workspace_id == workspace_id, Loan.returned_at.is_(None)
    )
    if user_id is not None:
        out = out.where(Loan.borrower_user_id == user_id)
    out = out.group_by(Loan.item_id).subquery()
    stmt = _item_query(workspace_id).join(out, out.c.item_id == Item.id).order_by(out.c.latest.desc())
    items = (await session.execute(stmt)).scalars().unique().all()
    return [await to_item_out(session, item) for item in items]


async def delete_item(session: AsyncSession, workspace_id: int, item_id: int) -> bool:
    item = await _lock_item(session, workspace_id, item_id)
    if item is None:
        return False
    out = await to_item_out(session, item)
    await delete_files(await list_attachments_for_item(session, workspace_id, item_id))
    for loan in await lending.get_open_loans(session, workspace_id, item_id):
        lending.end_loan(session, item, loan)
    await webhooks.queue(session, workspace_id, "item.deleted", out)
    await session.flush()
    await session.delete(item)
    await session.commit()
    return True


async def search_autocomplete(session: AsyncSession, workspace_id: int, q: str, limit: int = 10) -> dict:
    item_names: set[str] = set()
    if _is_postgres(session):
        rows = await session.execute(
            text(
                """
                SELECT DISTINCT name
                FROM items
                WHERE workspace_id = :workspace_id AND search_vector @@ websearch_to_tsquery('english', :q)
                LIMIT :limit
                """
            ),
            {"q": q, "workspace_id": workspace_id, "limit": limit},
        )
        item_names = {row[0] for row in rows.all()}
    else:
        try:
            rows = await session.execute(
                text(
                    """
                    SELECT DISTINCT i.name
                    FROM items i
                    JOIN items_fts ON items_fts.rowid = i.id
                    WHERE items_fts MATCH :q AND i.workspace_id = :workspace_id
                    LIMIT :limit
                    """
                ),
                {"q": q, "workspace_id": workspace_id, "limit": limit},
            )
            item_names = {row[0] for row in rows.all()}
        except OperationalError:
            await session.rollback()

    # Same reasoning as _search_item_ids: suggest partial-word matches too.
    name_rows = await session.execute(
        select(Item.name)
        .where(Item.workspace_id == workspace_id, Item.name.ilike(f"%{q}%"))
        .distinct()
        .limit(limit)
    )
    item_names.update(row[0] for row in name_rows.all())

    # Suggested by hosted search, best first, if they still exist.
    suggested = await item_search.complete_names(workspace_id, q, limit)
    if suggested:
        stmt = select(Item.name).where(Item.workspace_id == workspace_id, Item.name.in_(suggested)).distinct()
        existing = set(await session.scalars(stmt))
        suggested = [name for name in dict.fromkeys(suggested) if name in existing]

    areas = await list_locations(session, workspace_id, type=LocationType.area, search=q)
    containers = await list_locations(session, workspace_id, type=LocationType.container, search=q)
    bins = await list_locations(session, workspace_id, type=LocationType.bin, search=q)

    tag_rows = await session.execute(
        select(Tag)
        .where(Tag.workspace_id == workspace_id, Tag.name.ilike(f"%{q}%"))
        .order_by(Tag.name)
        .limit(limit)
    )
    tags = tag_rows.scalars().all()

    return {
        "items": list(dict.fromkeys([*suggested, *sorted(item_names, key=str.lower)]))[:limit],
        "areas": [{"id": a.id, "name": a.name} for a in areas[:limit]],
        "containers": [
            {"id": c.id, "name": c.name, "parent_name": c.parent_name} for c in containers[:limit]
        ],
        "bins": [{"id": b.id, "name": b.name, "parent_name": b.parent_name} for b in bins[:limit]],
        "tags": [{"id": t.id, "name": t.name} for t in tags],
    }
