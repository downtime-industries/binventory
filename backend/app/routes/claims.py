from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.oauth import get_current_user
from ..database import get_session
from ..models import WorkspaceClaim
from ..schemas import ClaimOut, ClaimPreview, ClaimRequest
from ..services.keyless import ClaimExpiredError, ClaimTakenError

router = APIRouter()


async def _get_claim(token: str, session: AsyncSession = Depends(get_session)) -> WorkspaceClaim:
    claim = await services.keyless.get_claim_by_token(session, token)
    if claim is None:
        raise HTTPException(status_code=404, detail="Claim link not found")
    return claim


@router.get("/claims/{token}", response_model=ClaimPreview)
async def preview_claim(
    response: Response,
    claim: WorkspaceClaim = Depends(_get_claim),
    session: AsyncSession = Depends(get_session),
):
    """Public. Never claims anything: chat apps fetch links to preview them."""
    response.headers["Cache-Control"] = "no-store"
    return await services.keyless.preview_claim(session, claim)


@router.post("/claims/{token}", response_model=ClaimOut)
async def claim_inventory(
    data: ClaimRequest = ClaimRequest(),
    username: str = Depends(get_current_user),
    claim: WorkspaceClaim = Depends(_get_claim),
    session: AsyncSession = Depends(get_session),
):
    workspace_id = claim.workspace_id
    user = await services.workspaces.get_or_create_user(session, username)
    try:
        await services.keyless.claim_inventory(session, claim, user, data.keep_agent_access)
    except ClaimTakenError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ClaimExpiredError as exc:
        raise HTTPException(status_code=410, detail=str(exc))
    return ClaimOut(workspace_id=workspace_id)
