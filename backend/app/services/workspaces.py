import secrets
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..auth.password import hash_password, verify_password
from ..core import config
from ..models import Invitation, Membership, MembershipRole, User, Workspace, WorkspaceClaim
from .entitlements import EntitlementLimitError, get_effective_entitlements

INVITATION_EXPIRY = timedelta(days=7)


class AuthError(ValueError):
    """User-facing auth/membership failures (bad credentials, email
    already taken, expired invite, last-owner removal, ...)."""


async def get_or_create_user(session: AsyncSession, username: str) -> User:
    existing = await get_user_by_username(session, username)
    if existing:
        return existing

    user = User(username=username)
    session.add(user)
    await session.commit()
    return user


async def get_user_by_email(session: AsyncSession, email: str) -> Optional[User]:
    stmt = select(User).where(User.email == email)
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_user_by_username(session: AsyncSession, username: str) -> Optional[User]:
    stmt = select(User).where(User.username == username)
    return (await session.execute(stmt)).scalar_one_or_none()


async def email_is_taken(session: AsyncSession, email: str) -> bool:
    """Admin addresses count as taken even with no account yet. Sign-up doesn't
    verify emails, so whoever registered one first would become admin.
    Callers can't tell the two cases apart, which keeps the address private."""
    return email in config.ADMIN_EMAILS or await get_user_by_email(session, email) is not None


async def get_workspace(session: AsyncSession, workspace_id: int) -> Optional[Workspace]:
    stmt = select(Workspace).where(Workspace.id == workspace_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def list_memberships(session: AsyncSession, user_id: int) -> list[Membership]:
    stmt = (
        select(Membership)
        .options(selectinload(Membership.workspace))
        .where(Membership.user_id == user_id)
        .order_by(Membership.workspace_id)
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_membership(
    session: AsyncSession, user_id: int, workspace_id: int
) -> Optional[Membership]:
    stmt = select(Membership).where(
        Membership.user_id == user_id, Membership.workspace_id == workspace_id
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def _sole_unclaimed_workspace(session: AsyncSession) -> Optional[Workspace]:
    """The one true "fresh self-hosted install" signal: exactly one
    workspace exists in the whole database, and nobody has joined it yet."""
    # Ones an agent started don't count: only a claim link may hand those over.
    started_by_agent = select(WorkspaceClaim.workspace_id)
    workspaces = (
        await session.execute(select(Workspace).where(Workspace.id.not_in(started_by_agent)).limit(2))
    ).scalars().all()
    if len(workspaces) != 1:
        return None

    workspace = workspaces[0]

    member_count = (
        await session.execute(
            select(func.count()).select_from(Membership).where(Membership.workspace_id == workspace.id)
        )
    ).scalar_one()
    return workspace if member_count == 0 else None


async def ensure_bootstrap_membership(session: AsyncSession, user: User) -> None:
    """Auto-join a brand new user into the sole *unclaimed* workspace, as
    its owner.

    This is what makes a fresh self-hosted install "just work" with no
    signup step: the first person to log in lands as owner of "the"
    workspace, whether it was just created fresh or backfilled from a
    pre-workspace install by the Phase 1 migration. Requiring the workspace
    to have zero members (not just "exactly one workspace exists") matters
    once real self-service registration exists (Phase 3) - without it, a
    second person registering an account would silently become a co-owner
    of the first person's already-claimed workspace.
    """
    existing = await list_memberships(session, user.id)
    if existing:
        return

    workspace = await _sole_unclaimed_workspace(session)
    if workspace is None:
        return

    session.add(Membership(user_id=user.id, workspace_id=workspace.id, role=MembershipRole.owner))
    await session.commit()


async def create_user(session: AsyncSession, email: str, password: str, allow_admin: bool = False) -> User:
    """An account with a password and no workspace yet. Doesn't commit.

    allow_admin is only for the create_admin command: see email_is_taken."""
    email = email.strip().lower()
    if not email or "@" not in email:
        raise AuthError("Enter a valid email address")
    if len(password) < 8:
        raise AuthError("Password must be at least 8 characters")

    taken = get_user_by_email if allow_admin else email_is_taken
    if await taken(session, email):
        raise AuthError("An account with that email already exists")

    user = User(username=email, email=email, password_hash=hash_password(password))
    session.add(user)
    await session.flush()
    return user


async def register_user(
    session: AsyncSession, email: str, password: str, allow_admin: bool = False
) -> User:
    """Create a password-based account and provision it a workspace.

    Mirrors ensure_bootstrap_membership's rule: the very first registrant
    on a fresh install joins the sole unclaimed workspace as owner. Anyone
    registering after that gets their own brand-new workspace - a second
    self-service signup is a new (hosted) customer, not someone who should
    land inside an existing household's inventory.
    """
    user = await create_user(session, email, password, allow_admin)

    workspace = await _sole_unclaimed_workspace(session)
    if workspace is not None:
        session.add(Membership(user_id=user.id, workspace_id=workspace.id, role=MembershipRole.owner))
    else:
        new_workspace = Workspace(name=f"{user.email}'s Workspace")
        session.add(new_workspace)
        await session.flush()
        session.add(Membership(user_id=user.id, workspace_id=new_workspace.id, role=MembershipRole.owner))

    await session.commit()
    return user


async def authenticate_user(session: AsyncSession, email: str, password: str) -> User:
    user = await get_user_by_email(session, email.strip().lower())
    if user is None or user.password_hash is None or not verify_password(password, user.password_hash):
        raise AuthError("Incorrect email or password")
    return user


# --- Invitations ---
# Shareable links, not emailed ones - self-hosted has no SMTP dependency to
# configure. The owner copies invite_url from the create response and
# sends it however they like.


async def _count_members(session: AsyncSession, workspace_id: int) -> int:
    """Borrowers are free, so plans don't count them."""
    stmt = (
        select(func.count())
        .select_from(Membership)
        .where(Membership.workspace_id == workspace_id, Membership.role != MembershipRole.borrower)
    )
    return (await session.execute(stmt)).scalar_one()


async def _check_member_limit(session: AsyncSession, workspace_id: int, role: MembershipRole) -> None:
    """Raised by both invite creation (so an owner never hands out a link
    that can only 402) and invite acceptance (the actual authoritative
    check - the only place that's safe against two pending invites being
    accepted around the same time)."""
    if role == MembershipRole.borrower:
        return
    effective = await get_effective_entitlements(session, workspace_id)
    if effective.max_members is None:
        return
    if await _count_members(session, workspace_id) >= effective.max_members:
        raise EntitlementLimitError(
            f"This workspace's plan includes {effective.max_members} "
            f"{'member' if effective.max_members == 1 else 'members'}. Upgrade to add more people."
        )


async def create_invitation(
    session: AsyncSession,
    workspace_id: int,
    invited_by_user_id: int,
    email: str,
    role: MembershipRole = MembershipRole.member,
) -> Invitation:
    email = email.strip().lower()
    if not email or "@" not in email:
        raise AuthError("Enter a valid email address")

    await _check_member_limit(session, workspace_id, role)

    invitation = Invitation(
        workspace_id=workspace_id,
        email=email,
        token=secrets.token_urlsafe(24),
        role=role,
        invited_by_user_id=invited_by_user_id,
        expires_at=datetime.utcnow() + INVITATION_EXPIRY,
    )
    session.add(invitation)
    await session.commit()
    return invitation


async def get_invitation_by_token(session: AsyncSession, token: str) -> Optional[Invitation]:
    stmt = (
        select(Invitation)
        .options(selectinload(Invitation.workspace))
        .where(Invitation.token == token)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


def invitation_is_valid(invitation: Invitation) -> bool:
    return invitation.accepted_at is None and invitation.expires_at > datetime.utcnow()


async def accept_invitation_as_new_user(
    session: AsyncSession, token: str, password: str, name: Optional[str] = None
) -> User:
    """Unauthenticated accept path: creates a brand-new account for the
    invited email and joins it to the workspace at the invitation's role."""
    invitation = await get_invitation_by_token(session, token)
    if invitation is None or not invitation_is_valid(invitation):
        raise AuthError("This invitation is invalid or has expired")

    if await email_is_taken(session, invitation.email):
        raise AuthError("An account with that email already exists - log in, then open the invite link again")

    if len(password) < 8:
        raise AuthError("Password must be at least 8 characters")

    await _check_member_limit(session, invitation.workspace_id, invitation.role)

    user = User(username=invitation.email, email=invitation.email, password_hash=hash_password(password))
    session.add(user)
    await session.flush()

    session.add(
        Membership(user_id=user.id, workspace_id=invitation.workspace_id, role=invitation.role, name=name or None)
    )
    invitation.accepted_at = datetime.utcnow()
    await session.commit()
    return user


async def accept_invitation_as_current_user(
    session: AsyncSession, token: str, user: User, name: Optional[str] = None
) -> Membership:
    """Authenticated accept path: attaches the already-logged-in user to
    the invitation's workspace. Possession of the (unguessable) invite
    link plus being logged in as some account is the trust bar here,
    matching how most products treat invite links - it need not be the
    exact account the invite was addressed to."""
    invitation = await get_invitation_by_token(session, token)
    if invitation is None:
        raise AuthError("This invitation is invalid or has expired")

    # Already-a-member is checked (and treated as a harmless no-op) before
    # the validity/expiry check, not after - otherwise re-opening an invite
    # link you already used would fail with "expired" instead of just
    # confirming you're already in, since accepting it the first time is
    # exactly what marks it accepted/no-longer-valid.
    existing_membership = await get_membership(session, user.id, invitation.workspace_id)
    if existing_membership is not None:
        return existing_membership

    if not invitation_is_valid(invitation):
        raise AuthError("This invitation is invalid or has expired")

    await _check_member_limit(session, invitation.workspace_id, invitation.role)

    membership = Membership(
        user_id=user.id, workspace_id=invitation.workspace_id, role=invitation.role, name=name or None
    )
    session.add(membership)
    invitation.accepted_at = datetime.utcnow()
    await session.commit()
    return membership


# --- Member management ---


async def list_members(session: AsyncSession, workspace_id: int) -> list[Membership]:
    stmt = (
        select(Membership)
        .options(selectinload(Membership.user))
        .where(Membership.workspace_id == workspace_id)
        .order_by(Membership.role, Membership.user_id)
    )
    return list((await session.execute(stmt)).scalars().all())


async def _check_not_last_owner(session: AsyncSession, workspace_id: int) -> None:
    owner_count = (
        await session.execute(
            select(func.count())
            .select_from(Membership)
            .where(Membership.workspace_id == workspace_id, Membership.role == MembershipRole.owner)
        )
    ).scalar_one()
    if owner_count <= 1:
        raise AuthError("A workspace must have at least one owner")


async def update_member(
    session: AsyncSession,
    workspace_id: int,
    user_id: int,
    name: Optional[str] = None,
    role: Optional[MembershipRole] = None,
) -> Optional[Membership]:
    """None leaves a field as it is; a blank name goes back to the username."""
    stmt = (
        select(Membership)
        .options(selectinload(Membership.user))
        .where(Membership.workspace_id == workspace_id, Membership.user_id == user_id)
    )
    membership = (await session.execute(stmt)).scalar_one_or_none()
    if membership is None:
        return None
    if role is not None and role != membership.role:
        if membership.role == MembershipRole.owner:
            await _check_not_last_owner(session, workspace_id)
        elif membership.role == MembershipRole.borrower:
            await _check_member_limit(session, workspace_id, role)
        membership.role = role
    if name is not None:
        membership.name = name or None
    await session.commit()
    return membership


async def remove_member(session: AsyncSession, workspace_id: int, user_id: int) -> bool:
    membership = await get_membership(session, user_id, workspace_id)
    if membership is None:
        return False

    if membership.role == MembershipRole.owner:
        await _check_not_last_owner(session, workspace_id)

    await session.delete(membership)
    await session.commit()
    return True
