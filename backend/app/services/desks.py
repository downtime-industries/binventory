"""Front desk mode: a shared tablet where people scan a tool and pick their
name. It never holds anyone's account, only a token that can lend and return in
one workspace. Whoever stands at it is trusted to pick their own name."""

import secrets
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.mcp_tokens import hash_mcp_token as hash_token
from ..auth.oauth import API_TOKEN_USERNAME
from ..models import Desk, Membership, Person, User
from ..schemas import DeskItem, DeskLoan, DeskPerson, ItemOut, LocationBreadcrumb
from .lending import Borrower, LoanError, member_as_borrower

TOKEN_PREFIX = "bvdesk_"
MAX_DESKS = 50
MAX_PEOPLE = 5000


class DeskError(ValueError):
    pass


# --- The tablets ---


async def create_desk(session: AsyncSession, workspace_id: int, name: str) -> tuple[Desk, str]:
    """Returns the desk and its token, which isn't kept."""
    if await session.scalar(select(func.count()).where(Desk.workspace_id == workspace_id)) >= MAX_DESKS:
        raise DeskError(f"You can have up to {MAX_DESKS} front desks. Remove one first.")
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    desk = Desk(workspace_id=workspace_id, name=name, token_hash=hash_token(token), created_at=datetime.utcnow())
    session.add(desk)
    await session.commit()
    return desk, token


async def list_desks(session: AsyncSession, workspace_id: int) -> list[Desk]:
    return list(await session.scalars(select(Desk).where(Desk.workspace_id == workspace_id).order_by(Desk.id)))


async def delete_desk(session: AsyncSession, workspace_id: int, desk_id: int) -> bool:
    desk = await session.scalar(select(Desk).where(Desk.id == desk_id, Desk.workspace_id == workspace_id))
    if desk is None:
        return False
    await session.delete(desk)
    await session.commit()
    return True


async def find_desk(session: AsyncSession, token: str) -> Optional[Desk]:
    desk = await session.scalar(select(Desk).where(Desk.token_hash == hash_token(token)))
    now = datetime.utcnow()
    if desk is not None and (desk.last_used_at is None or desk.last_used_at < now - timedelta(minutes=1)):
        await session.execute(
            update(Desk).where(Desk.id == desk.id).values(last_used_at=now).execution_options(synchronize_session=False)
        )
        await session.commit()
    return desk


# --- The names to pick from ---


def public_name(name: Optional[str]) -> Optional[str]:
    """Members without a name go by their email address. A shared screen shows
    only the first part of it."""
    return (name.split("@")[0] or "someone") if name else name


async def list_people(session: AsyncSession, workspace_id: int) -> list[Person]:
    rows = await session.scalars(select(Person).where(Person.workspace_id == workspace_id))
    return sorted(rows, key=lambda person: (person.name.casefold(), person.id))


async def list_names(session: AsyncSession, workspace_id: int, public: bool = True) -> list[DeskPerson]:
    """Everyone here, with an account or without. `public` is for a shared screen."""
    members = await session.execute(
        select(Membership.user_id, Membership.name, User.username)
        .join(User, User.id == Membership.user_id)
        .where(Membership.workspace_id == workspace_id, User.username != API_TOKEN_USERNAME)
    )
    names = [
        DeskPerson(key=f"m{m.user_id}", name=public_name(m.name or m.username) if public else m.name or m.username)
        for m in members
    ]
    names += [DeskPerson(key=f"p{p.id}", name=p.name) for p in await list_people(session, workspace_id)]
    return sorted(names, key=lambda person: (person.name.casefold(), person.key))


async def add_person(session: AsyncSession, workspace_id: int, name: str) -> Person:
    names = await list_names(session, workspace_id)
    # The name is all there is to tell people apart by.
    if name.casefold() in {person.name.casefold() for person in names}:
        raise DeskError(f"{name} is already on the list. If that's someone else, add a last name.")
    if len(names) >= MAX_PEOPLE:
        raise DeskError("The list of names is full. Ask the people who run this to remove some.")
    person = Person(workspace_id=workspace_id, name=name, created_at=datetime.utcnow())
    session.add(person)
    await session.commit()
    return person


async def delete_person(session: AsyncSession, workspace_id: int, person_id: int) -> bool:
    """Takes a name off the list. What they borrowed stays in the history."""
    person = await session.scalar(select(Person).where(Person.id == person_id, Person.workspace_id == workspace_id))
    if person is None:
        return False
    await session.delete(person)
    await session.commit()
    return True


async def find_borrower(session: AsyncSession, workspace_id: int, key: str) -> Borrower:
    kind, id = key[0], int(key[1:])
    if kind == "m":
        return await member_as_borrower(session, workspace_id, id)
    person = await session.scalar(select(Person).where(Person.id == id, Person.workspace_id == workspace_id))
    if person is None:
        raise LoanError("That name isn't on the list any more")
    return Borrower(name=person.name, person_id=person.id)


# --- What the tablet shows ---


def _path(place: Optional[LocationBreadcrumb]) -> str:
    levels = (place.area, place.container, place.bin) if place else ()
    return " > ".join(level.name for level in levels if level)


def to_desk_item(item: ItemOut) -> DeskItem:
    """No costs, serial numbers or notes: anyone can walk up to it."""
    return DeskItem(
        id=item.id,
        name=item.name,
        place=_path(item.location or item.checked_out_from),
        quantity=item.quantity,
        available=item.available,
        loans=[
            DeskLoan(id=loan.id, quantity=loan.quantity, borrower_name=public_name(loan.borrower_name), due_on=loan.due_on)
            for loan in item.loans
        ],
        training=item.training.name if item.training else None,
    )
