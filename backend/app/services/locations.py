from datetime import datetime
from typing import Optional

from sqlalchemy import bindparam, delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import ALLOWED_PARENT_TYPES, Attachment, Item, Location, LocationType, RecentItemLocation
from ..schemas import LocationBreadcrumb, LocationDetail, LocationRef, LocationSummary
from . import keyless, search_index
from .attachments import delete_files, list_attachments_for_location, to_attachment_out

CHILD_PREVIEW_LIMIT = 6
RECENT_LOCATIONS_LIMIT = 5

# Every recursive CTE re-checks workspace_id at each step (not just on the
# starting root) - defense in depth so a cross-workspace parent link could
# never let a query walk out of its workspace, even if some future bug
# allowed one to form. Isolation is enforced here, not just at the route
# layer.
_STATS_FOR_ROOTS_SQL = text(
    """
    WITH RECURSIVE tree(root_id, id) AS (
        SELECT id, id FROM locations WHERE id IN :root_ids AND workspace_id = :workspace_id
        UNION ALL
        SELECT tree.root_id, l.id FROM locations l
        JOIN tree ON l.parent_id = tree.id
        WHERE l.workspace_id = :workspace_id
    )
    SELECT tree.root_id AS root_id,
           COUNT(i.id) AS item_count,
           COALESCE(SUM(i.quantity), 0) AS total_quantity
    FROM tree
    LEFT JOIN items i ON i.location_id = tree.id AND i.workspace_id = :workspace_id
    GROUP BY tree.root_id
    """
).bindparams(bindparam("root_ids", expanding=True))

_DESCENDANTS_SQL = text(
    """
    WITH RECURSIVE tree(id) AS (
        SELECT id FROM locations WHERE id = :root_id AND workspace_id = :workspace_id
        UNION ALL
        SELECT l.id FROM locations l
        JOIN tree ON l.parent_id = tree.id
        WHERE l.workspace_id = :workspace_id
    )
    SELECT id FROM tree
    """
)


class LocationError(ValueError):
    pass


async def get_descendant_ids(session: AsyncSession, workspace_id: int, root_id: int) -> list[int]:
    result = await session.execute(_DESCENDANTS_SQL, {"root_id": root_id, "workspace_id": workspace_id})
    return [row[0] for row in result.all()]


async def get_stats_for_ids(
    session: AsyncSession, workspace_id: int, root_ids: list[int]
) -> dict[int, tuple[int, int]]:
    if not root_ids:
        return {}
    result = await session.execute(_STATS_FOR_ROOTS_SQL, {"root_ids": root_ids, "workspace_id": workspace_id})
    return {row.root_id: (row.item_count, row.total_quantity) for row in result.all()}


async def get_or_create_location(
    session: AsyncSession, workspace_id: int, name: str, type: LocationType, parent_id: Optional[int]
) -> Location:
    name = name.strip()
    if not name:
        raise LocationError("Location name cannot be empty")

    stmt = select(Location).where(
        Location.workspace_id == workspace_id,
        Location.type == type,
        Location.parent_id == parent_id,
        Location.name == name,
    )
    existing = (await session.execute(stmt)).scalar_one_or_none()
    if existing:
        return existing

    await keyless.check_capacity(session, workspace_id, new_locations=1, texts={"location name": name})
    location = Location(workspace_id=workspace_id, name=name, type=type, parent_id=parent_id)
    session.add(location)
    await session.flush()
    return location


async def resolve_location_chain(
    session: AsyncSession,
    workspace_id: int,
    area: Optional[str],
    container: Optional[str],
    bin: Optional[str],
) -> Optional[Location]:
    """Get-or-create the area/container/bin chain, returning the most specific node.

    Any level may be omitted (mirrors the old flexibility of only setting some
    of area/container/bin on an item) while still storing a single normalized
    location id under the hood.
    """
    area_loc = (
        await get_or_create_location(session, workspace_id, area, LocationType.area, None)
        if area
        else None
    )
    container_loc = (
        await get_or_create_location(
            session, workspace_id, container, LocationType.container, area_loc.id if area_loc else None
        )
        if container
        else None
    )
    bin_loc = (
        await get_or_create_location(
            session, workspace_id, bin, LocationType.bin, container_loc.id if container_loc else None
        )
        if bin
        else None
    )
    return bin_loc or container_loc or area_loc


async def get_breadcrumb(session: AsyncSession, location: Optional[Location]) -> Optional[LocationBreadcrumb]:
    if location is None:
        return None

    chain: list[Location] = []
    node: Optional[Location] = location
    while node is not None:
        chain.append(node)
        if node.parent_id is None:
            break
        node = await session.get(Location, node.parent_id)

    breadcrumb = LocationBreadcrumb()
    for node in chain:
        ref = LocationRef.model_validate(node)
        setattr(breadcrumb, node.type.value, ref)
    return breadcrumb


async def record_recent_location(
    session: AsyncSession, user_id: int, workspace_id: int, location_id: int
) -> None:
    """Upsert this user's use of `location_id` just now, for the New Item
    form's recent-suggestions list. One row per (user, workspace, location)
    - reusing a location bumps its timestamp instead of adding a new row,
    so callers never need to prune history to keep "5 most recent" cheap.
    """
    stmt = select(RecentItemLocation).where(
        RecentItemLocation.user_id == user_id,
        RecentItemLocation.workspace_id == workspace_id,
        RecentItemLocation.location_id == location_id,
    )
    existing = (await session.execute(stmt)).scalar_one_or_none()
    if existing:
        existing.last_used_at = datetime.utcnow()
    else:
        session.add(
            RecentItemLocation(
                user_id=user_id,
                workspace_id=workspace_id,
                location_id=location_id,
                last_used_at=datetime.utcnow(),
            )
        )


async def list_recent_locations(
    session: AsyncSession, user_id: int, workspace_id: int
) -> list[LocationBreadcrumb]:
    stmt = (
        select(RecentItemLocation)
        .where(RecentItemLocation.user_id == user_id, RecentItemLocation.workspace_id == workspace_id)
        .order_by(RecentItemLocation.last_used_at.desc())
        .limit(RECENT_LOCATIONS_LIMIT)
    )
    recents = (await session.execute(stmt)).scalars().all()

    breadcrumbs = []
    for recent in recents:
        location = await get_location(session, workspace_id, recent.location_id)
        # A location deleted after being recorded here cascades the delete
        # to this row too (FK ondelete=CASCADE) - the None check is just
        # defense against a stale read racing that delete, not the normal path.
        if location is not None:
            breadcrumbs.append(await get_breadcrumb(session, location))
    return breadcrumbs


def _validate_parent_type(type: LocationType, parent: Optional[Location]) -> None:
    parent_type = parent.type if parent else None
    if parent_type not in ALLOWED_PARENT_TYPES[type]:
        raise LocationError(
            f"A {type.value} cannot be nested under a "
            f"{parent_type.value if parent_type else 'top-level'} location"
        )


async def list_locations(
    session: AsyncSession,
    workspace_id: int,
    type: Optional[LocationType] = None,
    parent_id: Optional[int] = None,
    search: Optional[str] = None,
) -> list[LocationSummary]:
    stmt = select(Location).where(Location.workspace_id == workspace_id)
    if type is not None:
        stmt = stmt.where(Location.type == type)
    if parent_id is not None:
        stmt = stmt.where(Location.parent_id == parent_id)
    if search:
        stmt = stmt.where(Location.name.ilike(f"%{search}%"))
    stmt = stmt.order_by(Location.name)

    locations = (await session.execute(stmt)).scalars().all()
    stats = await get_stats_for_ids(session, workspace_id, [loc.id for loc in locations])

    parent_ids = {loc.parent_id for loc in locations if loc.parent_id is not None}
    parents = {}
    if parent_ids:
        parent_rows = (
            await session.execute(
                select(Location).where(Location.workspace_id == workspace_id, Location.id.in_(parent_ids))
            )
        ).scalars()
        parents = {p.id: p for p in parent_rows}

    summaries = []
    for loc in locations:
        item_count, total_quantity = stats.get(loc.id, (0, 0))
        parent = parents.get(loc.parent_id) if loc.parent_id else None
        summaries.append(
            LocationSummary(
                id=loc.id,
                name=loc.name,
                type=loc.type,
                parent_id=loc.parent_id,
                parent_name=parent.name if parent else None,
                item_count=item_count,
                total_quantity=total_quantity,
            )
        )
    return summaries


async def get_location(session: AsyncSession, workspace_id: int, location_id: int) -> Optional[Location]:
    stmt = select(Location).where(Location.id == location_id, Location.workspace_id == workspace_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_location_detail(
    session: AsyncSession, workspace_id: int, location_id: int
) -> Optional[LocationDetail]:
    location = await get_location(session, workspace_id, location_id)
    if location is None:
        return None

    breadcrumb = await get_breadcrumb(session, location)

    children_stmt = (
        select(Location)
        .where(Location.workspace_id == workspace_id, Location.parent_id == location.id)
        .order_by(Location.name)
    )
    all_children = (await session.execute(children_stmt)).scalars().all()
    children_stats = await get_stats_for_ids(session, workspace_id, [c.id for c in all_children])

    children = [
        LocationSummary(
            id=c.id,
            name=c.name,
            type=c.type,
            parent_id=c.parent_id,
            parent_name=location.name,
            item_count=children_stats.get(c.id, (0, 0))[0],
            total_quantity=children_stats.get(c.id, (0, 0))[1],
        )
        for c in all_children[:CHILD_PREVIEW_LIMIT]
    ]

    descendant_ids = await get_descendant_ids(session, workspace_id, location.id)
    items_stmt = (
        select(Item)
        .options(
            selectinload(Item.location),
            selectinload(Item.checked_out_from_location),
            selectinload(Item.tags),
            selectinload(Item.open_loans),
            selectinload(Item.training),
        )
        .where(Item.workspace_id == workspace_id, Item.location_id.in_(descendant_ids))
        .order_by(Item.name)
    )
    items = (await session.execute(items_stmt)).scalars().unique().all()

    stats = await get_stats_for_ids(session, workspace_id, [location.id])
    item_count, total_quantity = stats.get(location.id, (0, 0))

    attachments = await list_attachments_for_location(session, workspace_id, location.id)

    from .items import to_item_out

    return LocationDetail(
        id=location.id,
        name=location.name,
        type=location.type,
        parent_id=location.parent_id,
        parent_name=None,
        item_count=item_count,
        total_quantity=total_quantity,
        breadcrumb=breadcrumb,
        children=children,
        children_total=len(all_children),
        items=[await to_item_out(session, item) for item in items],
        attachments=[to_attachment_out(a) for a in attachments],
    )


async def create_location(
    session: AsyncSession, workspace_id: int, name: str, type: LocationType, parent_id: Optional[int]
) -> Location:
    parent = await get_location(session, workspace_id, parent_id) if parent_id is not None else None
    if parent_id is not None and parent is None:
        raise LocationError("Parent location not found")
    _validate_parent_type(type, parent)
    location = await get_or_create_location(session, workspace_id, name, type, parent_id)
    await session.commit()
    return location


async def update_location(
    session: AsyncSession,
    workspace_id: int,
    location_id: int,
    name: Optional[str] = None,
    parent_id: Optional[int] = ...,  # sentinel: ... means "leave unchanged"
) -> Optional[Location]:
    location = await get_location(session, workspace_id, location_id)
    if location is None:
        return None

    if name is not None:
        await keyless.check_capacity(session, workspace_id, texts={"location name": name})
        location.name = name.strip()

    if parent_id is not ...:
        if parent_id == location.id:
            raise LocationError("A location cannot be its own parent")
        # get_location() is workspace-scoped, so this also rejects (as "not
        # found") an attempt to move a location under another workspace's id.
        parent = await get_location(session, workspace_id, parent_id) if parent_id is not None else None
        if parent_id is not None and parent is None:
            raise LocationError("Parent location not found")
        if parent_id is not None:
            descendants = set(await get_descendant_ids(session, workspace_id, location.id))
            if parent_id in descendants:
                raise LocationError("Cannot move a location under its own descendant")
        _validate_parent_type(location.type, parent)
        location.parent_id = parent_id

    await session.flush()
    await search_index.queue_places(session, await get_descendant_ids(session, workspace_id, location.id))
    await session.commit()
    await session.refresh(location)
    return location


async def delete_location(session: AsyncSession, workspace_id: int, location_id: int) -> bool:
    location = await get_location(session, workspace_id, location_id)
    if location is None:
        return False
    # The places inside it go too, along with their photos.
    going = await get_descendant_ids(session, workspace_id, location_id)
    photos = select(Attachment).where(
        Attachment.workspace_id == workspace_id, Attachment.location_id.in_({location_id, *going})
    )
    await delete_files(list((await session.scalars(photos)).all()))
    await search_index.queue_places(session, {location_id, *going})
    await session.execute(
        delete(Location).where(Location.id == location_id, Location.workspace_id == workspace_id)
    )
    await session.commit()
    return True
