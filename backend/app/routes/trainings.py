from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.workspace import Access, get_access, get_current_workspace
from ..database import get_session
from ..schemas import TrainingCandidate, TrainingName, TrainingOut, TrainingRef
from ..services.trainings import TrainingError

router = APIRouter()

TrainingId = Annotated[int, Path(ge=1, le=2**31 - 1)]
PersonKey = Annotated[str, Path(pattern=r"^[mp][1-9]\d{0,8}$")]

_NOT_FOUND = HTTPException(status_code=404, detail="Training not found")


@router.get("/trainings", response_model=list[TrainingOut])
async def list_trainings(
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
    access: Access = Depends(get_access),
):
    # A token isn't told anyone's email address.
    return await services.trainings.list_trainings(session, workspace_id, public=access.user_id is None)


@router.get("/trainings/people", response_model=list[TrainingCandidate])
async def list_people(
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
    access: Access = Depends(get_access),
):
    """Everyone who can be marked as trained, with an account or without."""
    return await services.trainings.list_people(session, workspace_id, public=access.user_id is None)


@router.post("/trainings", response_model=TrainingRef)
async def create_training(
    data: TrainingName,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    try:
        return await services.trainings.save_training(session, workspace_id, data.name)
    except TrainingError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/trainings/{training_id}", response_model=TrainingRef)
async def rename_training(
    training_id: TrainingId,
    data: TrainingName,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    try:
        training = await services.trainings.save_training(session, workspace_id, data.name, training_id)
    except TrainingError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if training is None:
        raise _NOT_FOUND
    return training


@router.delete("/trainings/{training_id}")
async def delete_training(
    training_id: TrainingId,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    if not await services.trainings.delete_training(session, workspace_id, training_id):
        raise _NOT_FOUND
    return {"message": "Training deleted"}


@router.put("/trainings/{training_id}/people/{key}")
async def mark_trained(
    training_id: TrainingId,
    key: PersonKey,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    if not await services.trainings.mark_trained(session, workspace_id, training_id, key):
        raise HTTPException(status_code=404, detail="Training or person not found")
    return {"message": "Marked as trained"}


@router.delete("/trainings/{training_id}/people/{key}")
async def unmark_trained(
    training_id: TrainingId,
    key: PersonKey,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    if not await services.trainings.unmark_trained(session, workspace_id, training_id, key):
        raise _NOT_FOUND
    return {"message": "No longer marked as trained"}
