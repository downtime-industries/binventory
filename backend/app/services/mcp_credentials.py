from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.mcp_tokens import display_prefix, generate_mcp_token, hash_mcp_token
from ..models import MCPCredential, MCPCredentialScope
from .entitlements import EntitlementLimitError, get_effective_entitlements


async def create_credential(
    session: AsyncSession, workspace_id: int, name: str, scope: MCPCredentialScope
) -> tuple[MCPCredential, str]:
    """Returns (credential, raw_token) - the raw token is only ever
    available here, at creation time; only its hash is persisted."""
    effective = await get_effective_entitlements(session, workspace_id)
    if not effective.mcp_enabled:
        raise EntitlementLimitError("MCP access isn't included in this workspace's current plan.")

    token = generate_mcp_token()
    credential = MCPCredential(
        workspace_id=workspace_id,
        name=name,
        token_hash=hash_mcp_token(token),
        token_prefix=display_prefix(token),
        scope=scope,
    )
    session.add(credential)
    await session.commit()
    return credential, token


async def list_credentials(session: AsyncSession, workspace_id: int) -> list[MCPCredential]:
    stmt = (
        select(MCPCredential)
        .where(MCPCredential.workspace_id == workspace_id)
        .order_by(MCPCredential.created_at)
    )
    return list((await session.execute(stmt)).scalars().all())


async def revoke_credential(session: AsyncSession, workspace_id: int, credential_id: int) -> bool:
    stmt = select(MCPCredential).where(
        MCPCredential.id == credential_id, MCPCredential.workspace_id == workspace_id
    )
    credential = (await session.execute(stmt)).scalar_one_or_none()
    if credential is None:
        return False

    await session.delete(credential)
    await session.commit()
    return True


async def get_credential_by_token(session: AsyncSession, token: str) -> Optional[MCPCredential]:
    """Looks up a credential by its raw bearer token and opportunistically
    records last_used_at, so an owner can tell a stale credential apart
    from one still actively in use before deciding to revoke it."""
    stmt = select(MCPCredential).where(MCPCredential.token_hash == hash_mcp_token(token))
    credential = (await session.execute(stmt)).scalar_one_or_none()
    if credential is None:
        return None

    credential.last_used_at = datetime.utcnow()
    await session.commit()
    return credential
