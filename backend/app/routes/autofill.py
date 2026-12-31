from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.workspace import get_current_workspace
from ..database import get_session
from ..schemas import AutofillRequest, AutofillResult, AutofillStatus
from ..services.autofill import AutofillError, AutofillUnavailable
from ..services.entitlements import EntitlementLimitError

router = APIRouter()


@router.get("/autofill", response_model=AutofillStatus)
async def get_autofill_status(
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    return await services.autofill.get_status(session, workspace_id)


@router.post("/autofill", response_model=AutofillResult)
async def autofill_from_link(
    data: AutofillRequest,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    """Reads a product page and suggests an item. It isn't saved."""
    try:
        return await services.autofill.autofill(session, workspace_id, data.url)
    except AutofillError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except EntitlementLimitError as exc:
        raise HTTPException(status_code=402, detail=str(exc))
    except AutofillUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
