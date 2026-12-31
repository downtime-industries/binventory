from datetime import datetime
from typing import Optional

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Entitlements(Base):
    """What a workspace is allowed - assigned by the private billing control
    plane (never by anything in this repo talking to Stripe directly), read
    by Binventory to decide what a workspace can do.

    A workspace with no row here gets the no-plan default: unlimited, unless
    the operator set FREE_MAX_MEMBERS / FREE_STORAGE_QUOTA_BYTES /
    FREE_AUTOFILL_MONTHLY_LIMIT as the hosted product does. Self-hosted installs never need this table populated. `services/entitlements.py`'s
    `get_effective_entitlements` is the one place that
    default lives - nothing else should query this table directly.

    All fields are nullable = "no limit"/"included" - this table describes
    paid *conveniences* (per the product principle: charge for hosting/
    backups/MCP/support, never by crippling functionality), not a features
    matrix self-hosted needs to check against.
    """

    __tablename__ = "entitlements"

    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    plan_name: Mapped[str] = mapped_column(String, nullable=False, default="free")
    max_members: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    mcp_enabled: Mapped[bool] = mapped_column(default=True)
    storage_quota_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    autofill_monthly_limit: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
