"""Deleting an account, and everything that belongs only to it."""

import logging
from dataclasses import dataclass, field

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Invitation, Item, Membership, MembershipRole, User, Workspace
from ..schemas import AccountDeletionPreview, DeletedWorkspace
from . import attachments, billing, entitlements, keyless, lending

logger = logging.getLogger(__name__)


class LastOwnerError(ValueError):
    """The account is the only owner of a workspace other people use."""


class DeletionFailedError(RuntimeError):
    """A plan or a photo couldn't be removed, so the account was kept."""


@dataclass
class _Plan:
    delete: list[int] = field(default_factory=list)
    leave: list[int] = field(default_factory=list)
    blocked: list[int] = field(default_factory=list)


async def _plan(session: AsyncSession, user_id: int) -> _Plan:
    mine = select(Membership.workspace_id).where(Membership.user_id == user_id)
    stmt = select(Membership.workspace_id, Membership.user_id, Membership.role).where(
        Membership.workspace_id.in_(mine)
    )
    roles: dict[int, dict[int, MembershipRole]] = {}
    for workspace_id, member_id, role in await session.execute(stmt):
        roles.setdefault(workspace_id, {})[member_id] = role

    plan = _Plan()
    for workspace_id, members in sorted(roles.items()):
        my_role = members.pop(user_id)
        if not members:
            plan.delete.append(workspace_id)
        elif my_role == MembershipRole.owner and MembershipRole.owner not in members.values():
            plan.blocked.append(workspace_id)
        else:
            plan.leave.append(workspace_id)
    return plan


async def _names(session: AsyncSession, workspace_ids: list[int]) -> list[str]:
    stmt = select(Workspace.name).where(Workspace.id.in_(workspace_ids)).order_by(Workspace.id)
    return list((await session.scalars(stmt)).all())


async def preview_deletion(session: AsyncSession, user: User) -> AccountDeletionPreview:
    plan = await _plan(session, user.id)
    counted = (
        select(Item.workspace_id, func.count()).where(Item.workspace_id.in_(plan.delete)).group_by(Item.workspace_id)
    )
    counts = {workspace_id: count for workspace_id, count in await session.execute(counted)}
    deleted = []
    for workspace_id in plan.delete:
        paid = await entitlements.get_entitlements(session, workspace_id)
        deleted.append(
            DeletedWorkspace(
                name=(await _names(session, [workspace_id]))[0],
                item_count=counts.get(workspace_id, 0),
                paid_plan=paid.plan_name if paid else None,
            )
        )
    return AccountDeletionPreview(
        deleted=deleted,
        left=await _names(session, plan.leave),
        blocked=await _names(session, plan.blocked),
    )


async def _lock_user(session: AsyncSession, user_id: int) -> None:
    """Until commit or rollback, this account can't join anything."""
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(select(User.id).where(User.id == user_id).with_for_update())
    else:
        # SQLite has no row locks; any write takes the database's write lock.
        await session.execute(
            update(User)
            .where(User.id == user_id)
            .values(username=User.username)
            .execution_options(synchronize_session=False)
        )


async def delete_account(session: AsyncSession, user: User) -> None:
    """Workspaces nobody else is in go with the account; shared ones stay.

    What can fail comes first: plans, then photos, then the database in one
    go. Whatever fails, the account is still there to try again with, and
    nobody is ever charged for an account that no longer exists.
    """
    user_id, email = user.id, user.email
    try:
        await _lock_user(session, user_id)
        for workspace_id in sorted((await _plan(session, user_id)).delete):
            await keyless.lock_workspace(session, workspace_id)
        # Again, now that nobody can join a workspace that is about to go.
        plan = await _plan(session, user_id)
        if plan.blocked:
            names = ", ".join(await _names(session, plan.blocked))
            raise LastOwnerError(
                f"You're the only owner of {names}, and other people use it. Remove them on the members page first."
            )

        try:
            await billing.cancel_plans(plan.delete)
        except billing.BillingError as exc:
            raise DeletionFailedError(
                "Couldn't reach billing to cancel your plan, so nothing was deleted. Please try again later."
            ) from exc
        try:
            for workspace_id in plan.delete:
                await attachments.delete_workspace_files(workspace_id)
        except Exception as exc:
            logger.exception("Couldn't delete the photos of workspaces %s", plan.delete)
            raise DeletionFailedError(
                "Couldn't delete all your photos, so your account is still here. Please try again later."
            ) from exc

        # Everything else goes with these rows through ON DELETE CASCADE.
        bulk = {"synchronize_session": False}
        await session.execute(delete(Workspace).where(Workspace.id.in_(plan.delete)).execution_options(**bulk))
        if email:
            await session.execute(delete(Invitation).where(Invitation.email == email).execution_options(**bulk))
        await lending.forget_borrower(session, user_id)
        await session.execute(delete(User).where(User.id == user_id).execution_options(**bulk))
        await session.commit()
    except BaseException:
        await session.rollback()
        raise
