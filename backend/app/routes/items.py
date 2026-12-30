from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.workspace import get_current_user_id, get_current_workspace
from ..database import get_session
from ..schemas import (
    InventoryStats,
    ItemCheckIn,
    ItemCreate,
    ItemOut,
    ItemSort,
    ItemUpdate,
    LocationBreadcrumb,
    SearchResult,
)
from ..services.items import ItemError

router = APIRouter()


@router.get("/items", response_model=SearchResult)
async def get_items(
    search: Optional[str] = None,
    location_id: Optional[int] = None,
    tag: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
    unplaced: bool = False,
    sort: ItemSort = ItemSort.newest,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    items, total = await services.items.list_items(
        session,
        workspace_id,
        search=search,
        location_id=location_id,
        tag=tag,
        skip=skip,
        limit=limit,
        unplaced=unplaced,
        sort=sort,
    )
    return {"items": items, "total": total}


@router.get("/stats", response_model=InventoryStats)
async def get_inventory_stats(
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    return await services.items.get_inventory_stats(session, workspace_id)


@router.post("/items", response_model=ItemOut)
async def create_item(
    item: ItemCreate,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
    user_id: int = Depends(get_current_user_id),
):
    return await services.items.create_item(session, workspace_id, item, user_id=user_id)


@router.get("/items/recent-locations", response_model=list[LocationBreadcrumb])
async def get_recent_locations(
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
    user_id: int = Depends(get_current_user_id),
):
    return await services.locations.list_recent_locations(session, user_id, workspace_id)


@router.get("/items/checked-out", response_model=list[ItemOut])
async def get_checked_out_items(
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    return await services.items.list_checked_out_items(session, workspace_id)


@router.get("/items/{item_id}", response_model=ItemOut)
async def get_item(
    item_id: int,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    item = await services.items.get_item(session, workspace_id, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


@router.put("/items/{item_id}", response_model=ItemOut)
async def update_item(
    item_id: int,
    item: ItemUpdate,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    updated = await services.items.update_item(session, workspace_id, item_id, item)
    if updated is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return updated


@router.post("/items/{item_id}/check-out", response_model=ItemOut)
async def check_out_item(
    item_id: int,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    try:
        item = await services.items.check_out_item(session, workspace_id, item_id)
    except ItemError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


@router.post("/items/{item_id}/check-in", response_model=ItemOut)
async def check_in_item(
    item_id: int,
    data: ItemCheckIn,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    try:
        item = await services.items.check_in_item(
            session, workspace_id, item_id, area=data.area, container=data.container, bin=data.bin
        )
    except ItemError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


@router.delete("/items/{item_id}")
async def delete_item(
    item_id: int,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    deleted = await services.items.delete_item(session, workspace_id, item_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Item not found")
    return {"message": "Item deleted successfully"}


@router.get("/search/autocomplete")
async def search_autocomplete(
    q: str,
    limit: int = 10,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    return await services.items.search_autocomplete(session, workspace_id, q, limit)
