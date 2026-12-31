"""Who has what, since when, and when it's due back."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Item, Loan, Membership, Person, User, Workspace
from ..schemas import ItemOut, LoanOut, LoanStatus

DELETED_ACCOUNT = "Deleted account"


class LoanError(ValueError):
    pass


@dataclass(frozen=True)
class Borrower:
    """Someone with an account here, or only a name."""

    name: Optional[str] = None
    user_id: Optional[int] = None
    # For a name on the list of people without an account.
    person_id: Optional[int] = None


def _last_day_over() -> date:
    """The latest day that has ended everywhere. We don't know where the
    borrower is, so nothing is called overdue while it's still due that day."""
    return (datetime.utcnow() - timedelta(hours=12)).date() - timedelta(days=1)


def is_overdue(loan: Loan) -> bool:
    return loan.returned_at is None and loan.due_on is not None and loan.due_on <= _last_day_over()


def to_loan_out(loan: Loan) -> LoanOut:
    return LoanOut(
        id=loan.id,
        item_id=loan.item_id,
        item_name=loan.item_name,
        quantity=loan.quantity,
        borrower_user_id=loan.borrower_user_id,
        borrower_name=loan.borrower_name,
        taken_at=loan.taken_at,
        due_on=loan.due_on,
        returned_at=loan.returned_at,
        overdue=is_overdue(loan),
    )


def for_borrower(item: ItemOut, user_id: int) -> ItemOut:
    """What a borrower may see of an item: not who else has it, and not what
    it cost or its serial number."""
    loans = [
        loan if loan.borrower_user_id == user_id else loan.model_copy(update={"borrower_user_id": None, "borrower_name": None})
        for loan in item.loans
    ]
    return item.model_copy(
        update={"loans": loans, "cost": 0.0, "serial_number": None, "purchase_date": None, "warranty_until": None}
    )


# --- Who's borrowing ---


def _names():
    return select(Membership.user_id, Membership.name, User.username, User.email).join(
        User, User.id == Membership.user_id
    )


async def member_as_borrower(session: AsyncSession, workspace_id: int, user_id: int) -> Borrower:
    stmt = _names().where(Membership.workspace_id == workspace_id, Membership.user_id == user_id)
    row = (await session.execute(stmt)).one_or_none()
    if row is None:
        raise LoanError("They aren't a member here any more")
    return Borrower(name=row.name or row.username, user_id=user_id)


async def find_borrower(session: AsyncSession, workspace_id: int, text: str) -> Borrower:
    """The member with this email or name, or the name on
    the list of people without an account, or else just the name. A name two
    members share isn't linked to either."""
    wanted = text.casefold()
    rows = (await session.execute(_names().where(Membership.workspace_id == workspace_id))).all()
    matches = [r for r in rows if wanted in ((r.email or "").casefold(), r.username.casefold())]
    if not matches:
        matches = [r for r in rows if (r.name or "").casefold() == wanted]
    if not matches:
        people = await session.execute(select(Person.id, Person.name).where(Person.workspace_id == workspace_id))
        found = [p for p in people if p.name.casefold() == wanted]
        if len(found) == 1:
            return Borrower(name=found[0].name, person_id=found[0].id)
    if len(matches) != 1:
        return Borrower(name=text)
    return Borrower(name=matches[0].name or matches[0].username, user_id=matches[0].user_id)


# --- How long things are lent for ---


async def get_loan_days(session: AsyncSession, workspace_id: int) -> Optional[int]:
    return await session.scalar(select(Workspace.loan_days).where(Workspace.id == workspace_id))


async def set_loan_days(session: AsyncSession, workspace_id: int, days: Optional[int]) -> None:
    await session.execute(
        update(Workspace)
        .where(Workspace.id == workspace_id)
        .values(loan_days=days)
        .execution_options(synchronize_session=False)
    )
    await session.commit()


async def default_due_on(session: AsyncSession, workspace_id: int) -> Optional[date]:
    days = await get_loan_days(session, workspace_id)
    return datetime.utcnow().date() + timedelta(days=days) if days else None


def check_due_on(due_on: Optional[date]) -> None:
    # A day's leeway, as it may still be yesterday where they are.
    if due_on is not None and due_on < datetime.utcnow().date() - timedelta(days=1):
        raise LoanError("The due date has already passed")


async def borrower_due_on(session: AsyncSession, workspace_id: int, wanted: Optional[date]) -> Optional[date]:
    """Someone borrowing for themselves can bring it back sooner than the
    workspace's limit, but not later."""
    latest = await default_due_on(session, workspace_id)
    if latest is None or wanted is None:
        return wanted or latest
    # Tomorrow has already started east of here.
    if wanted > latest + timedelta(days=1):
        raise LoanError(f"Things are lent for up to {await get_loan_days(session, workspace_id)} days here")
    return wanted


# --- Loans ---


async def get_open_loans(session: AsyncSession, workspace_id: int, item_id: int) -> list[Loan]:
    stmt = (
        select(Loan)
        .where(Loan.workspace_id == workspace_id, Loan.item_id == item_id, Loan.returned_at.is_(None))
        .order_by(Loan.id)
        .execution_options(populate_existing=True)
    )
    return list((await session.scalars(stmt)).all())


def start_loan(session: AsyncSession, item: Item, borrower: Borrower, due_on: Optional[date], quantity: int) -> Loan:
    loan = Loan(
        workspace_id=item.workspace_id,
        item_id=item.id,
        item_name=item.name,
        quantity=quantity,
        borrower_user_id=borrower.user_id,
        borrower_name=borrower.name,
        taken_at=datetime.utcnow(),
        due_on=due_on,
    )
    session.add(loan)
    return loan


def end_loan(session: AsyncSession, item: Item, loan: Loan, quantity: Optional[int] = None) -> Loan:
    """Records that all of a loan is back, or some of it. Returns the loan
    that ended, which is a new one if the rest is still out."""
    now = datetime.utcnow()
    if quantity is None or quantity >= loan.quantity:
        loan.returned_at = now
        loan.item_name = item.name
        return loan
    loan.quantity -= quantity
    returned = Loan(
        workspace_id=loan.workspace_id,
        item_id=loan.item_id,
        item_name=item.name,
        quantity=quantity,
        borrower_user_id=loan.borrower_user_id,
        borrower_name=loan.borrower_name,
        taken_at=loan.taken_at,
        due_on=loan.due_on,
        returned_at=now,
    )
    session.add(returned)
    return returned


async def list_loans(
    session: AsyncSession,
    workspace_id: int,
    status: LoanStatus = LoanStatus.all,
    item_id: Optional[int] = None,
    user_id: Optional[int] = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[LoanOut], int]:
    where = [Loan.workspace_id == workspace_id]
    if item_id is not None:
        where.append(Loan.item_id == item_id)
    if user_id is not None:
        where.append(Loan.borrower_user_id == user_id)
    if status == LoanStatus.returned:
        where.append(Loan.returned_at.is_not(None))
    elif status != LoanStatus.all:
        where.append(Loan.returned_at.is_(None))
    if status == LoanStatus.overdue:
        where.append(Loan.due_on <= _last_day_over())

    total = await session.scalar(select(func.count()).select_from(Loan).where(*where))
    order = (Loan.due_on, Loan.id) if status == LoanStatus.overdue else (Loan.taken_at.desc(), Loan.id.desc())
    rows = await session.scalars(select(Loan).where(*where).order_by(*order).offset(skip).limit(limit))
    return [to_loan_out(loan) for loan in rows], total


async def change_due_on(
    session: AsyncSession, workspace_id: int, loan_id: int, due_on: Optional[date]
) -> Optional[LoanOut]:
    loan = await session.scalar(select(Loan).where(Loan.id == loan_id, Loan.workspace_id == workspace_id))
    if loan is None:
        return None
    if loan.returned_at is not None:
        raise LoanError("That has already been returned")
    check_due_on(due_on)
    loan.due_on = due_on
    loan.overdue_sent_at = None
    await session.commit()
    return to_loan_out(loan)


async def count_open_loans(session: AsyncSession, workspace_id: int, user_id: Optional[int] = None) -> int:
    """Everyone's, or one person's."""
    stmt = select(func.count()).select_from(Loan).where(Loan.workspace_id == workspace_id, Loan.returned_at.is_(None))
    if user_id is not None:
        stmt = stmt.where(Loan.borrower_user_id == user_id)
    return await session.scalar(stmt)


async def newly_overdue(session: AsyncSession, limit: int = 100) -> list[Loan]:
    stmt = (
        select(Loan)
        .where(
            Loan.returned_at.is_(None),
            Loan.overdue_sent_at.is_(None),
            Loan.item_id.is_not(None),
            Loan.due_on <= _last_day_over(),
        )
        .order_by(Loan.id)
        .limit(limit)
    )
    return list((await session.scalars(stmt)).all())


async def forget_borrower(session: AsyncSession, user_id: int) -> None:
    """Takes a deleted account's name out of the history it leaves behind."""
    await session.execute(
        update(Loan)
        .where(Loan.borrower_user_id == user_id)
        .values(borrower_name=DELETED_ACCOUNT)
        .execution_options(synchronize_session=False)
    )
