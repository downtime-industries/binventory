from fastapi import APIRouter, Depends, HTTPException, Path
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.workspace import get_current_user_id, get_current_workspace
from ..database import get_session
from ..schemas import ItemLabelTarget, LabelItem, LabelRequest, LabelSettings, LabelTarget
from ..services.locations import LocationError

router = APIRouter()


@router.get("/labels", response_model=LabelSettings)
async def get_label_settings(workspace_id: int = Depends(get_current_workspace)):
    return services.labels.get_settings()


@router.post("/labels", response_class=Response)
async def create_labels(
    options: LabelRequest,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    """QR labels for places and items, as a PDF to print."""
    try:
        pdf = await services.labels.create_labels(session, workspace_id, options)
    except LocationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="labels.pdf"'},
    )


@router.get("/labels/items", response_model=list[LabelItem])
async def list_label_items(
    session: AsyncSession = Depends(get_session), workspace_id: int = Depends(get_current_workspace)
):
    """Every item there could be a label for."""
    return await services.labels.list_label_items(session, workspace_id)


# Not tied to the open workspace: the label may be for another of theirs.
@router.get("/labels/{location_id}", response_model=LabelTarget)
async def open_label(
    location_id: int = Path(ge=1, le=2**31 - 1),
    session: AsyncSession = Depends(get_session),
    user_id: int = Depends(get_current_user_id),
):
    target = await services.labels.find_target(session, user_id, location_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Location not found")
    return target


@router.get("/labels/items/{item_id}", response_model=ItemLabelTarget)
async def open_item_label(
    item_id: int = Path(ge=1, le=2**31 - 1),
    session: AsyncSession = Depends(get_session),
    user_id: int = Depends(get_current_user_id),
):
    target = await services.labels.find_item_target(session, user_id, item_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return target
