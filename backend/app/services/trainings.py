"""Trainings, who has done them, and holding back the items that need one."""

from datetime import datetime
from typing import Optional

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Item, Membership, Person, TrainedPerson, Training
from ..schemas import TrainedPersonOut, TrainingCandidate, TrainingOut
from . import desks
from .lending import Borrower

MAX_TRAININGS = 200


class TrainingError(ValueError):
    pass


def _key(row: TrainedPerson) -> str:
    return f"m{row.user_id}" if row.user_id is not None else f"p{row.person_id}"


async def list_people(session: AsyncSession, workspace_id: int, public: bool = False) -> list[TrainingCandidate]:
    """Everyone who could be trained, with an account or without. `public`
    keeps email addresses out of it."""
    names = await desks.list_names(session, workspace_id, public=public)
    return [TrainingCandidate(key=person.key, name=person.name) for person in names]


async def list_trainings(session: AsyncSession, workspace_id: int, public: bool = False) -> list[TrainingOut]:
    trainings = await session.scalars(select(Training).where(Training.workspace_id == workspace_id))
    counts = dict(
        (
            await session.execute(
                select(Item.training_id, func.count())
                .where(Item.workspace_id == workspace_id, Item.training_id.is_not(None))
                .group_by(Item.training_id)
            )
        ).all()
    )
    trained: dict[int, dict[str, datetime]] = {}
    for row in await session.scalars(select(TrainedPerson).where(TrainedPerson.workspace_id == workspace_id)):
        trained.setdefault(row.training_id, {})[_key(row)] = row.trained_at
    people = await list_people(session, workspace_id, public)
    return [
        TrainingOut(
            id=training.id,
            name=training.name,
            item_count=counts.get(training.id, 0),
            people=[
                TrainedPersonOut(key=person.key, name=person.name, trained_at=trained[training.id][person.key])
                for person in people
                if person.key in trained.get(training.id, {})
            ],
        )
        for training in sorted(trainings, key=lambda training: (training.name.casefold(), training.id))
    ]


async def get_training(session: AsyncSession, workspace_id: int, training_id: int) -> Optional[Training]:
    return await session.scalar(
        select(Training).where(Training.id == training_id, Training.workspace_id == workspace_id)
    )


async def save_training(
    session: AsyncSession, workspace_id: int, name: str, training_id: Optional[int] = None
) -> Optional[Training]:
    """A new one, or a new name for one there is."""
    others = (await session.scalars(select(Training).where(Training.workspace_id == workspace_id))).all()
    if training_id is None:
        if len(others) >= MAX_TRAININGS:
            raise TrainingError(f"You can have up to {MAX_TRAININGS} trainings. Delete one first.")
        training = Training(workspace_id=workspace_id)
    else:
        training = next((other for other in others if other.id == training_id), None)
        if training is None:
            return None
    if any(other is not training and other.name.casefold() == name.casefold() for other in others):
        raise TrainingError(f"There is already a training called {name}.")
    training.name = name
    session.add(training)
    await session.commit()
    return training


async def delete_training(session: AsyncSession, workspace_id: int, training_id: int) -> bool:
    """The items that needed it can then be taken by anyone."""
    training = await get_training(session, workspace_id, training_id)
    if training is None:
        return False
    await session.delete(training)
    await session.commit()
    return True


def _who(key: str) -> dict[str, int]:
    return {"user_id" if key[0] == "m" else "person_id": int(key[1:])}


async def mark_trained(session: AsyncSession, workspace_id: int, training_id: int, key: str) -> bool:
    """False if there's no such training or person here."""
    if await get_training(session, workspace_id, training_id) is None:
        return False
    who = _who(key)
    if "user_id" in who:
        here = select(Membership.user_id).where(
            Membership.user_id == who["user_id"], Membership.workspace_id == workspace_id
        )
    else:
        here = select(Person.id).where(Person.id == who["person_id"], Person.workspace_id == workspace_id)
    if await session.scalar(here) is None:
        return False
    if await _is_trained(session, training_id, **who):
        return True
    session.add(
        TrainedPerson(training_id=training_id, workspace_id=workspace_id, trained_at=datetime.utcnow(), **who)
    )
    try:
        await session.commit()
    except IntegrityError:
        # Someone else just marked them, or just removed them.
        await session.rollback()
        return await _is_trained(session, training_id, **who)
    return True


async def unmark_trained(session: AsyncSession, workspace_id: int, training_id: int, key: str) -> bool:
    if await get_training(session, workspace_id, training_id) is None:
        return False
    await session.execute(
        delete(TrainedPerson)
        .where(TrainedPerson.training_id == training_id)
        .filter_by(**_who(key))
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return True


async def _is_trained(
    session: AsyncSession, training_id: int, user_id: Optional[int] = None, person_id: Optional[int] = None
) -> bool:
    if user_id is None and person_id is None:
        return False
    stmt = select(TrainedPerson.id).where(TrainedPerson.training_id == training_id)
    stmt = stmt.where(TrainedPerson.user_id == user_id if user_id is not None else TrainedPerson.person_id == person_id)
    return await session.scalar(stmt) is not None


async def check(session: AsyncSession, training: Optional[Training], borrower: Borrower) -> None:
    """Applies to everyone, however they borrow, and to staff as well. The
    message names no one, as it can end up on a shared screen."""
    if training is None:
        return
    if not await _is_trained(session, training.id, borrower.user_id, borrower.person_id):
        raise TrainingError(
            f'Only people marked as trained for "{training.name}" can take this. '
            "The people who run this inventory can mark someone on the training page."
        )
