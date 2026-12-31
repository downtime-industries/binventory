import enum
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Enum, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class MembershipRole(str, enum.Enum):
    owner = "owner"
    member = "member"
    # Can look around, take things and bring them back. Nothing else.
    borrower = "borrower"


class Workspace(Base):
    """The tenant boundary - everything holding customer data belongs to one
    of these. Self-hosted installs have exactly one; the hosted product has
    many. Called "workspace" (not "tenant") throughout the product/UI."""

    __tablename__ = "workspaces"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    # How many days things are lent for. Null means no due date by default.
    loan_days: Mapped[Optional[int]] = mapped_column(nullable=True)
    # The end of the link anyone can join with as a borrower. Null when it's off.
    join_token: Mapped[Optional[str]] = mapped_column(String, nullable=True, unique=True)

    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan"
    )


class User(Base):
    """`username` is the one identity string every auth method resolves to:
    the GitHub OAuth `sub` claim, "api-token" for the static-token machine
    credential, or the email address for password-based accounts (so
    get_or_create_user/get_current_workspace need no auth-method-specific
    branching). `password_hash` is null for GitHub-only accounts."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String, nullable=False, unique=True, index=True)
    email: Mapped[Optional[str]] = mapped_column(String, nullable=True, unique=True)
    password_hash: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    # Two-factor sign-in, on when there's a secret. The last code's time step is
    # kept so a code can't be used twice. Recovery codes are hashes, by spaces.
    totp_secret: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    totp_last_step: Mapped[Optional[int]] = mapped_column(nullable=True)
    recovery_codes: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    # Set here, not by the database: SQLite's clock only has whole seconds, and
    # sign-ins use this to tell an account from a later one with the same name.
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, server_default=func.now())

    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Membership(Base):
    __tablename__ = "memberships"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[MembershipRole] = mapped_column(
        Enum(MembershipRole), nullable=False, default=MembershipRole.member
    )

    # What this person is called here, shown on loans. Null means their username.
    name: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    user: Mapped["User"] = relationship(back_populates="memberships")
    workspace: Mapped["Workspace"] = relationship(back_populates="memberships")


class Invitation(Base):
    """A shareable link (not an emailed one - self-hosted has no SMTP
    dependency) that lets its holder join a workspace as the given role.
    The owner copies invite_url from the create-invitation response and
    sends it however they like."""

    __tablename__ = "invitations"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(String, nullable=False, index=True)
    token: Mapped[str] = mapped_column(String, nullable=False, unique=True, index=True)
    role: Mapped[MembershipRole] = mapped_column(
        Enum(MembershipRole), nullable=False, default=MembershipRole.member
    )
    invited_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    accepted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    workspace: Mapped["Workspace"] = relationship()
