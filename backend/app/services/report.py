"""The insurance report: a PDF of what someone owns, what it cost and where
it is, to keep somewhere safe or send with a claim.

`create_report` gathers everything from the database and storage; `render` in
report_pdf.py turns that into a PDF without touching either.
"""

import asyncio
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Attachment, Item, Location, LocationType
from ..schemas import ReportRequest, ReportSummary
from .attachments import read_files
from .entitlements import get_effective_entitlements
from .locations import get_descendant_ids
from .report_pdf import NO_PLACE, Report, ReportItem, render

PHOTOS_PER_ITEM = 4
# Keeps a huge inventory's report to a size that can be made and sent. The
# most expensive items get theirs first.
MAX_PHOTOS = 1000

# Photos are read all at once, so reports are made one at a time.
_one_at_a_time = asyncio.Semaphore(1)


class ReportError(ValueError):
    """There's nothing to report on. The text is safe to show."""


async def get_summary(session: AsyncSession, workspace_id: int) -> ReportSummary:
    def count_if(condition):
        return func.count().filter(condition)

    row = (
        await session.execute(
            select(
                func.count().label("item_count"),
                func.coalesce(func.sum(Item.quantity * Item.cost), 0.0).label("total_cost"),
                count_if(or_(Item.cost.is_(None), Item.cost <= 0)).label("without_cost"),
                count_if(~exists().where(Attachment.item_id == Item.id)).label("without_photo"),
                count_if(func.coalesce(Item.serial_number, "") == "").label("without_serial_number"),
            ).where(Item.workspace_id == workspace_id)
        )
    ).one()
    effective = await get_effective_entitlements(session, workspace_id)
    return ReportSummary(**row._mapping, photos_included=effective.report_photos)


def _report_date(today: Optional[date]) -> date:
    """The caller's own date, as long as it is today somewhere on Earth."""
    now = datetime.now(timezone.utc).date()
    return today if today and abs(today - now) <= timedelta(days=1) else now


def _chain(location_id: Optional[int], locations: dict[int, Location]) -> list[Location]:
    chain: list[Location] = []
    while location_id in locations and len(chain) < len(LocationType):
        chain.insert(0, locations[location_id])
        location_id = chain[0].parent_id
    return chain


async def create_report(session: AsyncSession, workspace_id: int, options: ReportRequest) -> bytes:
    locations = {
        location.id: location
        for location in (
            await session.execute(select(Location).where(Location.workspace_id == workspace_id))
        ).scalars()
    }

    stmt = select(Item).where(Item.workspace_id == workspace_id)
    if options.location_id is not None:
        if options.location_id not in locations:
            raise ReportError("That place doesn't exist any more.")
        inside = await get_descendant_ids(session, workspace_id, options.location_id)
        # Something checked out still belongs to the place it came from.
        stmt = stmt.where(or_(Item.location_id.in_(inside), Item.checked_out_from_location_id.in_(inside)))
    if options.min_cost:
        stmt = stmt.where(Item.cost >= options.min_cost)
    items = list((await session.execute(stmt)).scalars())
    if not items:
        raise ReportError("No items match, so there's nothing to put in a report.")

    effective = await get_effective_entitlements(session, workspace_id)
    keys: dict[int, list[str]] = {}
    photos_left_out = 0
    if options.photos and effective.report_photos:
        attachments = await session.execute(
            select(Attachment.item_id, Attachment.thumbnail_storage_key)
            .where(Attachment.workspace_id == workspace_id, Attachment.item_id.is_not(None))
            .order_by(Attachment.created_at, Attachment.id)
        )
        for item_id, key in attachments:
            keys.setdefault(item_id, []).append(key)

        room = MAX_PHOTOS
        for item in sorted(items, key=lambda i: (-(i.quantity or 0) * (i.cost or 0), i.id)):
            wanted = keys.get(item.id, [])
            keys[item.id] = wanted[: min(PHOTOS_PER_ITEM, room)]
            room -= len(keys[item.id])
            photos_left_out += len(wanted) - len(keys[item.id])

    report_items = []
    for item in items:
        checked_out = item.checked_out_at is not None
        chain = _chain(item.checked_out_from_location_id if checked_out else item.location_id, locations)
        path = " > ".join(location.name for location in chain)
        report_items.append(
            ReportItem(
                name=item.name,
                section=chain[0].name if chain else NO_PLACE,
                place=" ".join(filter(None, [path, "(checked out)" if checked_out else ""])),
                quantity=item.quantity or 0,
                cost=item.cost or 0.0,
                brand=item.brand,
                model=item.model,
                serial_number=item.serial_number,
                purchase_date=item.purchase_date,
                warranty_until=item.warranty_until,
                description=item.description,
                photo_keys=keys.get(item.id, []),
            )
        )

    scope = " > ".join(location.name for location in _chain(options.location_id, locations))
    report = Report(
        items=report_items,
        day=_report_date(options.today),
        prepared_for=options.prepared_for,
        address=options.address,
        policy_number=options.policy_number,
        scope=scope or None,
        min_cost=options.min_cost or None,
    )

    async with _one_at_a_time:
        wanted = [key for item in report_items for key in item.photo_keys]
        photos = await read_files(wanted)
        report.photos_left_out = photos_left_out + len(wanted) - len(photos)
        return await asyncio.to_thread(render, report, photos)
