"""QR labels for places. Each one holds a short link, `/p/<id>`, which finds
the place whatever it's called now and whichever workspace is open."""

import asyncio
from typing import Optional
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import config
from ..models import Location, Membership
from ..schemas import LabelRequest, LabelSettings, LabelSheet, LabelTarget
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


async def create_labels(session: AsyncSession, workspace_id: int, options: LabelRequest) -> bytes:
    """One label per place, in the order asked for."""
    rows = await session.execute(
        select(Location.id, Location.name, Location.parent_id).where(Location.workspace_id == workspace_id)
    )
    places = {row.id: row for row in rows}
    wanted = list(dict.fromkeys(options.location_ids))
    if any(id not in places for id in wanted):
        raise LocationError("Some of those places don't exist any more. Reload the page and try again.")

    base = config.FRONTEND_URL.rstrip("/")
    labels = []
    for id in wanted:
        above: list[str] = []
        parent = places.get(places[id].parent_id)
        while parent is not None and len(above) < 2:  # an area and a container at most
            above.insert(0, parent.name)
            parent = places.get(parent.parent_id)
        labels.append(Label(name=places[id].name, inside=" > ".join(above), url=f"{base}/p/{id}"))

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
