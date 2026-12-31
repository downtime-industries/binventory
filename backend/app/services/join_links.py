"""One link for everyone who borrows from a workspace, to hand out or put on
the wall. It only ever makes borrowers, and an owner can replace it or turn it
off. People who already joined stay."""

import secrets
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Membership, MembershipRole, User, Workspace
from . import workspaces
from .workspaces import AuthError


async def get_token(session: AsyncSession, workspace_id: int) -> Optional[str]:
    return await session.scalar(select(Workspace.join_token).where(Workspace.id == workspace_id))


async def _set_token(session: AsyncSession, workspace_id: int, token: Optional[str]) -> None:
    await session.execute(
        update(Workspace)
        .where(Workspace.id == workspace_id)
        .values(join_token=token)
        .execution_options(synchronize_session=False)
    )
    await session.commit()


async def renew(session: AsyncSession, workspace_id: int) -> str:
    """Turns the link on, or swaps it for a new one so the old one stops."""
    # Short, so the code is easy to scan, and still far too long to guess.
    token = secrets.token_urlsafe(16)
    await _set_token(session, workspace_id, token)
    return token


async def turn_off(session: AsyncSession, workspace_id: int) -> None:
    await _set_token(session, workspace_id, None)


async def find_workspace(session: AsyncSession, token: str) -> Optional[Workspace]:
    return await session.scalar(select(Workspace).where(Workspace.join_token == token))


async def _workspace_or_refuse(session: AsyncSession, token: str) -> Workspace:
    workspace = await find_workspace(session, token)
    if workspace is None:
        raise AuthError("This link has been turned off or replaced. Ask for the new one.")
    return workspace


def _add_borrower(session: AsyncSession, workspace: Workspace, user: User, name: str) -> None:
    session.add(
        Membership(user_id=user.id, workspace_id=workspace.id, role=MembershipRole.borrower, name=name)
    )


async def join(session: AsyncSession, token: str, user: User, name: str) -> Workspace:
    """Someone already here keeps the role and name they have."""
    workspace = await _workspace_or_refuse(session, token)
    if await workspaces.get_membership(session, user.id, workspace.id) is None:
        _add_borrower(session, workspace, user, name)
        await session.commit()
    return workspace


async def join_as_new_user(
    session: AsyncSession, token: str, email: str, password: str, name: str
) -> tuple[Workspace, User]:
    workspace = await _workspace_or_refuse(session, token)
    user = await workspaces.create_user(session, email, password)
    _add_borrower(session, workspace, user, name)
    await session.commit()
    return workspace, user
