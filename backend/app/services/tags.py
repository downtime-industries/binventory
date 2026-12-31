from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import Item, Location, Tag, item_tags
from ..schemas import LocationSummary, TagDetail, TagWithCount
from . import keyless


async def get_or_create_tag(session: AsyncSession, workspace_id: int, name: str) -> Tag:
    name = name.strip()
    stmt = select(Tag).where(Tag.workspace_id == workspace_id, Tag.name == name)
    existing = (await session.execute(stmt)).scalar_one_or_none()
    if existing:
        return existing

    await keyless.check_capacity(session, workspace_id, new_tags=1, texts={"tag name": name})
    tag = Tag(workspace_id=workspace_id, name=name)
    session.add(tag)
    await session.flush()
    return tag


async def list_tags(session: AsyncSession, workspace_id: int) -> list[TagWithCount]:
    stmt = (
        select(Tag.id, Tag.name, func.count(item_tags.c.item_id).label("item_count"))
        .outerjoin(item_tags, item_tags.c.tag_id == Tag.id)
        .where(Tag.workspace_id == workspace_id)
        .group_by(Tag.id)
        .order_by(Tag.name)
    )
    rows = (await session.execute(stmt)).all()
    return [TagWithCount(id=r.id, name=r.name, item_count=r.item_count) for r in rows]


async def get_tag_by_name(session: AsyncSession, workspace_id: int, name: str) -> Optional[Tag]:
    stmt = select(Tag).where(Tag.workspace_id == workspace_id, Tag.name == name)
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_tag_detail(session: AsyncSession, workspace_id: int, name: str) -> Optional[TagDetail]:
    tag = await get_tag_by_name(session, workspace_id, name)
    if tag is None:
        return None

    items_stmt = (
        select(Item)
        .options(
            selectinload(Item.location),
            selectinload(Item.checked_out_from_location),
            selectinload(Item.tags),
            selectinload(Item.open_loans),
            selectinload(Item.training),
        )
        .join(item_tags, item_tags.c.item_id == Item.id)
        .where(item_tags.c.tag_id == tag.id, Item.workspace_id == workspace_id)
        .order_by(Item.name)
    )
    items = (await session.execute(items_stmt)).scalars().unique().all()

    total_quantity = sum(item.quantity for item in items)

    location_ids = {item.location_id for item in items if item.location_id is not None}
    locations_by_id: dict[int, Location] = {}
    if location_ids:
        loc_rows = (
            await session.execute(
                select(Location).where(Location.workspace_id == workspace_id, Location.id.in_(location_ids))
            )
        ).scalars()
        locations_by_id = {loc.id: loc for loc in loc_rows}

    # Walk each item's location chain to collect the distinct areas,
    # containers, and bins associated with this tag (mirrors the old
    # "up to 9 of each" tag detail behavior).
    areas: dict[int, Location] = {}
    containers: dict[int, Location] = {}
    bins: dict[int, Location] = {}

    async def collect(location: Location) -> None:
        node: Optional[Location] = location
        while node is not None:
            if node.type.value == "area":
                areas[node.id] = node
            elif node.type.value == "container":
                containers[node.id] = node
            elif node.type.value == "bin":
                bins[node.id] = node
            if node.parent_id is None:
                break
            if node.parent_id in locations_by_id:
                node = locations_by_id[node.parent_id]
            else:
                # Still workspace-scoped: a tag's items can only reference
                # locations in the same workspace by construction, but this
                # guards against that invariant ever being violated.
                node = await session.get(Location, node.parent_id)
                if node is not None and node.workspace_id != workspace_id:
                    node = None

    for loc in locations_by_id.values():
        await collect(loc)

    def to_summary(loc: Location) -> LocationSummary:
        return LocationSummary(id=loc.id, name=loc.name, type=loc.type)

    from .items import to_item_out

    return TagDetail(
        id=tag.id,
        name=tag.name,
        item_count=len(items),
        total_quantity=total_quantity,
        areas=[to_summary(loc) for loc in list(areas.values())[:9]],
        containers=[to_summary(loc) for loc in list(containers.values())[:9]],
        bins=[to_summary(loc) for loc in list(bins.values())[:9]],
        items=[await to_item_out(session, item) for item in items],
    )
