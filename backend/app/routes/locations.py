from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.workspace import Access, get_access, get_current_workspace
from ..database import get_session
from ..schemas import LocationCreate, LocationDetail, LocationSummary, LocationType, LocationUpdate
from ..services.locations import LocationError
from .viewing import show_items

router = APIRouter()


@router.get("/locations", response_model=list[LocationSummary])
async def list_locations(
    type: Optional[LocationType] = None,
    parent_id: Optional[int] = None,
    search: Optional[str] = None,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(get_access),
):
    return await services.locations.list_locations(
        session, access.workspace_id, type=type, parent_id=parent_id, search=search
    )


@router.post("/locations", response_model=LocationSummary)
async def create_location(
    location: LocationCreate,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    try:
        created = await services.locations.create_location(
            session, workspace_id, location.name, location.type, location.parent_id
        )
    except LocationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return LocationSummary(id=created.id, name=created.name, type=created.type, parent_id=created.parent_id)


@router.get("/locations/{location_id}", response_model=LocationDetail)
async def get_location_detail(
    location_id: int,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(get_access),
):
    detail = await services.locations.get_location_detail(session, access.workspace_id, location_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Location not found")
    detail.items = show_items(detail.items, access)
    return detail


@router.patch("/locations/{location_id}", response_model=LocationSummary)
async def update_location(
    location_id: int,
    update: LocationUpdate,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    try:
        parent_id = update.parent_id if "parent_id" in update.model_fields_set else ...
        updated = await services.locations.update_location(
            session, workspace_id, location_id, name=update.name, parent_id=parent_id
        )
    except LocationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if updated is None:
        raise HTTPException(status_code=404, detail="Location not found")
    return LocationSummary(id=updated.id, name=updated.name, type=updated.type, parent_id=updated.parent_id)


@router.delete("/locations/{location_id}")
async def delete_location(
    location_id: int,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    deleted = await services.locations.delete_location(session, workspace_id, location_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Location not found")
    return {"message": "Location deleted successfully"}
