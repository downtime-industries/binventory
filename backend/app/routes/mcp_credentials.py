from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.workspace import require_owner
from ..database import get_session
from ..schemas import MCPCredentialCreate, MCPCredentialCreated, MCPCredentialOut
from ..services.entitlements import EntitlementLimitError

router = APIRouter()


@router.post("/mcp-credentials", response_model=MCPCredentialCreated)
async def create_mcp_credential(
    data: MCPCredentialCreate,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(require_owner),
):
    try:
        credential, token = await services.mcp_credentials.create_credential(
            session, workspace_id, data.name, data.scope
        )
    except EntitlementLimitError as exc:
        raise HTTPException(status_code=402, detail=str(exc))
    return MCPCredentialCreated(
        id=credential.id,
        name=credential.name,
        token_prefix=credential.token_prefix,
        scope=credential.scope,
        created_at=credential.created_at,
        last_used_at=credential.last_used_at,
        token=token,
    )


@router.get("/mcp-credentials", response_model=list[MCPCredentialOut])
async def list_mcp_credentials(
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(require_owner),
):
    return await services.mcp_credentials.list_credentials(session, workspace_id)


@router.delete("/mcp-credentials/{credential_id}")
async def revoke_mcp_credential(
    credential_id: int,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(require_owner),
):
    revoked = await services.mcp_credentials.revoke_credential(session, workspace_id, credential_id)
    if not revoked:
        raise HTTPException(status_code=404, detail="MCP credential not found")
    return {"message": "MCP credential revoked"}
