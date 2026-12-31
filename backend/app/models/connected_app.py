from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class ConnectedApp(Base):
    """One person letting one app, such as ChatGPT, use one workspace over
    OAuth. Deleting the row disconnects the app at once."""

    __tablename__ = "connected_apps"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    client_id: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    can_write: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    # Null until the app trades its code for tokens; not listed until then.
    connected_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class ConnectedAppToken(Base):
    """An authorization code, access token or refresh token. Only its hash
    is stored."""

    __tablename__ = "connected_app_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    app_id: Mapped[int] = mapped_column(
        ForeignKey("connected_apps.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # "code", "access" or "refresh"
    kind: Mapped[str] = mapped_column(String, nullable=False)
    token_hash: Mapped[str] = mapped_column(String, nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    # Codes and refresh tokens work once. Kept afterwards to notice reuse.
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # Codes only.
    redirect_uri: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    code_challenge: Mapped[Optional[str]] = mapped_column(String, nullable=True)
