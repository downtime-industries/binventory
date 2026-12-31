"""Works out which area, container or bin an agent means by the names it gives.

The service layer takes the names literally: a "garage" next to an existing
"Garage" becomes a second area, and "Bin 3" on its own becomes a loose bin
rather than the one in the garage. This maps names onto what already exists.
"""

import difflib
from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Location, LocationType
from ..schemas import LocationBreadcrumb

LEVELS = (LocationType.area, LocationType.container, LocationType.bin)


class PlaceError(ValueError):
    """The names don't point at one place. The text is shown to the agent."""


@dataclass(eq=False)
class Place:
    name: str
    type: LocationType
    parent: Optional["Place"] = None
    # None for a place that is only planned.
    id: Optional[int] = None

    @property
    def chain(self) -> list["Place"]:
        return [*(self.parent.chain if self.parent else []), self]

    @property
    def path(self) -> str:
        return " > ".join(p.name for p in self.chain)

    def level_name(self, level: LocationType) -> str:
        return next((p.name for p in self.chain if p.type == level), "")


def breadcrumb_path(breadcrumb: Optional[LocationBreadcrumb]) -> Optional[str]:
    if breadcrumb is None:
        return None
    levels = (breadcrumb.area, breadcrumb.container, breadcrumb.bin)
    return " > ".join(ref.name for ref in levels if ref) or None


def _fold(name: str) -> str:
    return " ".join(name.casefold().split())


@dataclass
class Places:
    all: list[Place]
    planned: list[Place] = field(default_factory=list)

    @classmethod
    async def load(cls, session: AsyncSession, workspace_id: int) -> "Places":
        rows = (
            await session.execute(
                select(Location.id, Location.name, Location.type, Location.parent_id)
                .where(Location.workspace_id == workspace_id)
            )
        ).all()
        by_id = {row.id: Place(row.name, row.type, id=row.id) for row in rows}
        for row in rows:
            by_id[row.id].parent = by_id.get(row.parent_id)
        return cls(sorted(by_id.values(), key=lambda p: (p.path.casefold(), p.id)))

    def get(self, location_id: int) -> Optional[Place]:
        return next((p for p in self.all if p.id == location_id), None)

    def named(self, name: str) -> list[Place]:
        """Places with this name, or this "Garage > Shelf" style path."""
        whole = [p for p in self.all if _fold(p.name) == _fold(name)]
        if whole or ">" not in name:
            return whole
        *above, last = [_fold(part) for part in name.split(">")]
        matches = []
        for place in self.all:
            parents = [_fold(p.name) for p in place.chain[:-1]]
            if _fold(place.name) == last and parents[len(parents) - len(above) :] == above:
                matches.append(place)
        return matches

    def closest(self, name: str, limit: int = 3) -> list[Place]:
        by_name: dict[str, list[Place]] = {}
        for place in self.all:
            by_name.setdefault(_fold(place.name), []).append(place)
        wanted = _fold(name.split(">")[-1])
        near = difflib.get_close_matches(wanted, by_name, n=limit, cutoff=0.6)
        words = set(wanted.split())
        near += [n for n in by_name if n not in near and words & set(n.split())]
        return [place for n in near for place in by_name[n]][:limit]

    def resolve(
        self,
        area: Optional[str],
        container: Optional[str],
        bin: Optional[str],
        near: Optional[Place] = None,
    ) -> Optional[Place]:
        """The place these names mean, planning any part that doesn't exist.

        A level left out is filled in when only one existing place fits.
        `near` is where the item is now, which settles ties.
        """
        given = {
            level: name.strip()
            for level, name in zip(LEVELS, (area, container, bin))
            if name and name.strip()
        }
        if not given:
            return None
        lowest = max(given, key=LEVELS.index)

        def fits(place: Place) -> bool:
            return place.type == lowest and all(
                _fold(place.level_name(level)) == _fold(name) for level, name in given.items()
            )

        candidates = [p for p in self.all if fits(p)]
        if len(candidates) > 1:
            candidates = self._narrow(candidates, given, near)
        if len(candidates) > 1:
            options = "; ".join(p.path for p in candidates[:5])
            above = " and ".join(l.value for l in LEVELS[: LEVELS.index(lowest)])
            advice = f"Pass {above} as well" if above else "Match the capital letters exactly"
            raise PlaceError(
                f'"{given[lowest]}" could be {len(candidates)} places: {options}. {advice} to say which.'
            )
        if candidates:
            return candidates[0]

        if lowest == LocationType.bin and LocationType.area in given and LocationType.container not in given:
            # A bin can't sit directly in an area, so the area would be lost.
            raise PlaceError(
                f'There is no bin "{given[lowest]}" in "{area}" yet, and a new bin needs a container. '
                f'Pass container too, or pass "{given[lowest]}" as the container instead of the bin.'
            )

        above = {level: name for level, name in given.items() if level != lowest}
        if above:
            parent = self.resolve(
                above.get(LocationType.area), above.get(LocationType.container), None, near
            )
        else:
            parent_level = LEVELS[LEVELS.index(lowest) - 1] if lowest != LocationType.area else None
            parent = next((p for p in near.chain if p.type == parent_level), None) if near else None
        place = Place(given[lowest], lowest, parent)
        self.all.append(place)
        self.planned.append(place)
        return place

    def forget_planned(self, keep: int) -> None:
        """Drops places planned after the first `keep` of them."""
        dropped = set(self.planned[keep:])
        self.planned = self.planned[:keep]
        self.all = [p for p in self.all if p not in dropped]

    @staticmethod
    def _narrow(candidates: list[Place], given: dict, near: Optional[Place]) -> list[Place]:
        exact = [p for p in candidates if all(p.level_name(level) == name for level, name in given.items())]
        candidates = exact or candidates
        if near:
            here = set(near.chain)
            shared = [len(here & set(p.chain[:-1])) for p in candidates]
            if max(shared):
                candidates = [p for p, n in zip(candidates, shared) if n == max(shared)]
        literal = [p for p in candidates if len(p.chain) == len(given)]
        return literal if len(candidates) > 1 and literal else candidates
