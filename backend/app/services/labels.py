"""QR labels for places and items. Each one holds a short link, `/p/<id>` or
`/i/<id>`, which finds it whatever it's called now and whichever workspace is
open."""

import asyncio
from typing import Optional
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import config
from ..models import Item, Location, Membership
from ..schemas import ItemLabelTarget, LabelItem, LabelRequest, LabelSettings, LabelSheet, LabelTarget
from .labels_pdf import SHEETS, Label, render
from .locations import LocationError

_one_at_a_time = asyncio.Semaphore(1)


def get_settings() -> LabelSettings:
    host = urlparse(config.FRONTEND_URL).hostname or ""
    return LabelSettings(
        address=config.FRONTEND_URL.rstrip("/"),
        opens_on_phones=host not in ("localhost", "127.0.0.1", "::1", ""),
        sheets=[LabelSheet(id=id, name=sheet.name, per_sheet=sheet.per_sheet) for id, sheet in SHEETS.items()],
    )


async def _load_places(session: AsyncSession, workspace_id: int) -> dict:
    rows = await session.execute(
        select(Location.id, Location.name, Location.parent_id).where(Location.workspace_id == workspace_id)
    )
    return {row.id: row for row in rows}


def _path(places: dict, id: Optional[int]) -> str:
    """Like "Garage > Shelf 2"."""
    names: list[str] = []
    place = places.get(id)
    while place is not None and len(names) < 3:  # an area, a container and a bin at most
        names.insert(0, place.name)
        place = places.get(place.parent_id)
    return " > ".join(names)


async def list_label_items(session: AsyncSession, workspace_id: int) -> list[LabelItem]:
    """Every item, by name, with where it's kept even if it's out now."""
    places = await _load_places(session, workspace_id)
    rows = await session.execute(
        select(Item.id, Item.name, Item.location_id, Item.checked_out_from_location_id)
        .where(Item.workspace_id == workspace_id)
        .order_by(func.lower(Item.name), Item.id)
    )
    return [
        LabelItem(id=id, name=name, inside=_path(places, here or taken_from)) for id, name, here, taken_from in rows
    ]


async def create_labels(session: AsyncSession, workspace_id: int, options: LabelRequest) -> bytes:
    """One label per place, then per item, in the order asked for."""
    places = await _load_places(session, workspace_id)
    items = {item.id: item for item in await list_label_items(session, workspace_id)} if options.item_ids else {}
    place_ids, item_ids = dict.fromkeys(options.location_ids), dict.fromkeys(options.item_ids)
    if not (place_ids.keys() <= places.keys() and item_ids.keys() <= items.keys()):
        raise LocationError("Some of those don't exist any more. Reload the page and try again.")

    base = config.FRONTEND_URL.rstrip("/")
    labels = [
        Label(name=places[id].name, inside=_path(places, places[id].parent_id), url=f"{base}/p/{id}")
        for id in place_ids
    ]
    labels += [Label(name=items[id].name, inside=items[id].inside, url=f"{base}/i/{id}") for id in item_ids]

    sheet = SHEETS[options.sheet]
    async with _one_at_a_time:
        return await asyncio.to_thread(render, labels, sheet, options.skip % sheet.per_sheet, options.outlines)


async def find_target(session: AsyncSession, user_id: int, location_id: int) -> Optional[LabelTarget]:
    """What a label opens, in any workspace this person belongs to."""
    row = (
        await session.execute(
            select(Location.id, Location.type, Location.workspace_id)
            .join(Membership, Membership.workspace_id == Location.workspace_id)
            .where(Location.id == location_id, Membership.user_id == user_id)
        )
    ).first()
    return LabelTarget(**row._mapping) if row else None


async def find_item_target(session: AsyncSession, user_id: int, item_id: int) -> Optional[ItemLabelTarget]:
    row = (
        await session.execute(
            select(Item.id, Item.workspace_id)
            .join(Membership, Membership.workspace_id == Item.workspace_id)
            .where(Item.id == item_id, Membership.user_id == user_id)
        )
    ).first()
    return ItemLabelTarget(**row._mapping) if row else None
