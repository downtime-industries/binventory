from datetime import datetime
from typing import Optional

from sqlalchemy import and_, case, func, or_, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import Item, Location, LocationType, Tag, item_tags
from ..schemas import InventoryStats, ItemCreate, ItemOut, ItemSort, ItemUpdate, TagRef
from . import keyless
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


class ItemError(ValueError):
    pass


def _item_query(workspace_id: int):
    return (
        select(Item)
        .options(
            selectinload(Item.location),
            selectinload(Item.checked_out_from_location),
            selectinload(Item.tags),
        )
        .where(Item.workspace_id == workspace_id)
    )


async def _fetch_item(session: AsyncSession, workspace_id: int, item_id: int) -> Optional[Item]:
    stmt = _item_query(workspace_id).where(Item.id == item_id)
    return (await session.execute(stmt)).scalar_one_or_none()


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
    sort: ItemSort = ItemSort.newest,
) -> tuple[list[ItemOut], int]:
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
        if not ids:
            return [], 0
        stmt = stmt.where(Item.id.in_(ids))

    count_stmt = select(func.count()).select_from(stmt.with_only_columns(Item.id).subquery())
    total = (await session.execute(count_stmt)).scalar_one()

    stmt = stmt.order_by(*_SORT_ORDER[sort]).offset(skip).limit(limit)
    items = (await session.execute(stmt)).scalars().unique().all()

    return [await to_item_out(session, item) for item in items], total


async def get_inventory_stats(session: AsyncSession, workspace_id: int) -> InventoryStats:
    in_use = Item.checked_out_at.is_not(None)
    unplaced = and_(Item.location_id.is_(None), Item.checked_out_at.is_(None))
    row = (
        await session.execute(
            select(
                func.count(Item.id).label("item_count"),
                func.coalesce(func.sum(Item.quantity), 0).label("total_quantity"),
                func.coalesce(func.sum(Item.quantity * Item.cost), 0.0).label("total_value"),
                func.coalesce(func.sum(case((in_use, 1), else_=0)), 0).label("checked_out_count"),
                func.coalesce(func.sum(case((unplaced, 1), else_=0)), 0).label("unplaced_count"),
            ).where(Item.workspace_id == workspace_id)
        )
    ).one()
    return InventoryStats(**row._mapping)


async def get_item(session: AsyncSession, workspace_id: int, item_id: int) -> Optional[ItemOut]:
    item = await _fetch_item(session, workspace_id, item_id)
    if item is None:
        return None
    return await to_item_out(session, item)


def _texts(data: ItemCreate | ItemUpdate) -> dict:
    fields = ("name", "description", "url", "tags", "brand", "model", "serial_number")
    return {field: getattr(data, field) for field in fields}


async def create_item(
    session: AsyncSession,
    workspace_id: int,
    data: ItemCreate,
    user_id: Optional[int] = None,
    commit: bool = True,
) -> ItemOut:
    await keyless.check_capacity(session, workspace_id, new_items=1, texts=_texts(data))
    location = await resolve_location_chain(session, workspace_id, data.area, data.container, data.bin)

    tags = []
    for tag_name in data.tags or []:
        tags.append(await get_or_create_tag(session, workspace_id, tag_name))

    # Passing location/tags in the constructor (rather than assigning after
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
    )
    session.add(item)

    # user_id is only known for the authenticated web form flow (see the
    # /items route) - callers like the MCP server that create items without
    # a specific attributable user simply skip recent-location tracking.
    if location is not None and user_id is not None:
        await record_recent_location(session, user_id, workspace_id, location.id)

    # A bulk import adds many items and commits once, so it's all or nothing.
    await (session.commit() if commit else session.flush())

    return await to_item_out(session, item)


def _override_name(new_value: Optional[str], current_ref) -> Optional[str]:
    """Any explicitly-passed value wins; otherwise fall back to whatever
    that level already was. Shared by update_item and check_in_item, whose
    area/container/bin args have identical "unset = leave as-is" semantics."""
    value = new_value if new_value is not None else (current_ref.name if current_ref else None)
    return value or None


async def update_item(
    session: AsyncSession, workspace_id: int, item_id: int, data: ItemUpdate
) -> Optional[ItemOut]:
    item = await _fetch_item(session, workspace_id, item_id)
    if item is None:
        return None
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

    if data.area is not None or data.container is not None or data.bin is not None:
        # A checked-out item has no current location - fall back to where it
        # was checked out from instead, so e.g. passing just bin="Bin 5" to
        # edit a checked-out item's destination keeps its recorded
        # area/container rather than dropping them.
        current = await get_breadcrumb(session, item.location or item.checked_out_from_location)

        area_name = _override_name(data.area, current.area if current else None)
        container_name = _override_name(data.container, current.container if current else None)
        bin_name = _override_name(data.bin, current.bin if current else None)

        new_location = await resolve_location_chain(session, workspace_id, area_name, container_name, bin_name)
        # Assigning the relationship (not just location_id) keeps the
        # already-loaded `location` attribute in sync for the to_item_out
        # call below - setting only the FK would leave it pointing at the
        # stale, previously-loaded Location object.
        item.location = new_location
        # Explicitly (re)assigning a location is itself a check-in - an
        # item can't simultaneously have a real location and be "out".
        item.checked_out_from_location = None
        item.checked_out_at = None

    if data.tags is not None:
        item.tags.clear()
        for tag_name in data.tags:
            tag = await get_or_create_tag(session, workspace_id, tag_name)
            item.tags.append(tag)

    await session.commit()
    # `updated_at` is a server-side onupdate value - SQLAlchemy expires it
    # after the UPDATE flush, so it must be re-fetched with an explicit
    # (awaited) refresh rather than touched via implicit lazy-load.
    await session.refresh(item, attribute_names=["updated_at"])

    return await to_item_out(session, item)


async def check_out_item(session: AsyncSession, workspace_id: int, item_id: int) -> Optional[ItemOut]:
    """Unassign an item from its bin because it's being taken to use,
    remembering exactly where it came from (any level - area, container, or
    bin) so check_in_item can put it back there by default."""
    item = await _fetch_item(session, workspace_id, item_id)
    if item is None:
        return None
    if item.checked_out_at is not None:
        raise ItemError("Item is already checked out")

    item.checked_out_from_location = item.location
    item.location = None
    item.checked_out_at = datetime.utcnow()

    await session.commit()
    await session.refresh(item, attribute_names=["updated_at"])

    return await to_item_out(session, item)


async def check_in_item(
    session: AsyncSession,
    workspace_id: int,
    item_id: int,
    area: Optional[str] = None,
    container: Optional[str] = None,
    bin: Optional[str] = None,
) -> Optional[ItemOut]:
    """Return a checked-out item to storage. area/container/bin each
    independently default to the level it was checked out from, so an
    all-omitted call puts it back exactly where it came from."""
    item = await _fetch_item(session, workspace_id, item_id)
    if item is None:
        return None
    if item.checked_out_at is None:
        raise ItemError("Item is not checked out")

    origin = await get_breadcrumb(session, item.checked_out_from_location)

    area_name = _override_name(area, origin.area if origin else None)
    container_name = _override_name(container, origin.container if origin else None)
    bin_name = _override_name(bin, origin.bin if origin else None)

    new_location = await resolve_location_chain(session, workspace_id, area_name, container_name, bin_name)
    item.location = new_location
    item.checked_out_from_location = None
    item.checked_out_at = None

    await session.commit()
    await session.refresh(item, attribute_names=["updated_at"])

    return await to_item_out(session, item)


async def list_checked_out_items(session: AsyncSession, workspace_id: int) -> list[ItemOut]:
    stmt = _item_query(workspace_id).where(Item.checked_out_at.isnot(None)).order_by(Item.checked_out_at.desc())
    items = (await session.execute(stmt)).scalars().unique().all()
    return [await to_item_out(session, item) for item in items]


async def delete_item(session: AsyncSession, workspace_id: int, item_id: int) -> bool:
    item = await _fetch_item(session, workspace_id, item_id)
    if item is None:
        return False
    await delete_files(await list_attachments_for_item(session, workspace_id, item_id))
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
        "items": sorted(item_names, key=str.lower)[:limit],
        "areas": [{"id": a.id, "name": a.name} for a in areas[:limit]],
        "containers": [
            {"id": c.id, "name": c.name, "parent_name": c.parent_name} for c in containers[:limit]
        ],
        "bins": [{"id": b.id, "name": b.name, "parent_name": b.parent_name} for b in bins[:limit]],
        "tags": [{"id": t.id, "name": t.name} for t in tags],
    }
