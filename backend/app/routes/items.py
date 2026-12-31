from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.workspace import Access, get_access, get_current_user_id, get_current_workspace
from ..database import get_session
from ..schemas import (
    InventoryStats,
    ItemCheckIn,
    ItemCheckOut,
    ItemCreate,
    ItemOut,
    ItemSort,
    ItemUpdate,
    LocationBreadcrumb,
    SearchClick,
    SearchResult,
)
from ..services.items import ItemError
from ..services.lending import LoanError
from .viewing import show_items as _show

router = APIRouter()


def _searcher(access: Access) -> str:
    return services.item_search.searcher(access.workspace_id, access.user_id)


@router.get("/items", response_model=SearchResult)
async def get_items(
    search: Optional[str] = None,
    location_id: Optional[int] = None,
    tag: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
    unplaced: bool = False,
    sort: Optional[ItemSort] = None,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(get_access),
):
    ranking = await services.item_search.rank(session, access.workspace_id, search, _searcher(access))
    items, total = await services.items.list_items(
        session,
        access.workspace_id,
        search=search,
        location_id=location_id,
        tag=tag,
        skip=skip,
        limit=limit,
        unplaced=unplaced,
        sort=sort,
        ranking=ranking,
    )
    return {"items": _show(items, access), "total": total, "search_id": ranking and ranking.query_id}


@router.get("/stats", response_model=InventoryStats)
async def get_inventory_stats(
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(get_access),
):
    stats = await services.items.get_inventory_stats(session, access.workspace_id)
    if access.is_borrower:
        stats.total_value = 0.0
        stats.unplaced_count = 0
        stats.checked_out_count = await services.lending.count_open_loans(session, access.workspace_id, access.user_id)
    return stats


@router.post("/items", response_model=ItemOut)
async def create_item(
    item: ItemCreate,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
    access: Access = Depends(get_access),
):
    try:
        return await services.items.create_item(session, workspace_id, item, user_id=access.user_id)
    except ItemError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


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
    access: Access = Depends(get_access),
):
    """Everything that's out. Borrowers see only what they have."""
    items = await services.items.list_checked_out_items(
        session, access.workspace_id, user_id=access.user_id if access.is_borrower else None
    )
    return _show(items, access)


@router.get("/items/{item_id}", response_model=ItemOut)
async def get_item(
    item_id: int,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(get_access),
):
    item = await services.items.get_item(session, access.workspace_id, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return _show([item], access)[0]


@router.put("/items/{item_id}", response_model=ItemOut)
async def update_item(
    item_id: int,
    item: ItemUpdate,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
    access: Access = Depends(get_access),
):
    try:
        updated = await services.items.update_item(session, workspace_id, item_id, item)
    except ItemError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if updated is None:
        raise HTTPException(status_code=404, detail="Item not found")
    if (item.area, item.container, item.bin) != (None, None, None):
        await services.item_search.used(session, workspace_id, _searcher(access), item_id, "move")
    return updated


@router.post("/items/{item_id}/check-out", response_model=ItemOut)
async def check_out_item(
    item_id: int,
    data: Optional[ItemCheckOut] = None,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(get_access),
):
    """Borrowers can only take things themselves, for as long as the
    workspace allows."""
    data = data or ItemCheckOut()
    if data.borrower and access.is_borrower:
        raise HTTPException(status_code=403, detail="You can only check things out for yourself.")
    lending = services.lending
    try:
        if access.is_borrower:
            due_on = await lending.borrower_due_on(session, access.workspace_id, data.due_on)
        elif "due_on" in data.model_fields_set:
            due_on = data.due_on
        else:
            due_on = await lending.default_due_on(session, access.workspace_id)
        if data.borrower:
            borrower = await lending.find_borrower(session, access.workspace_id, data.borrower)
        elif access.user_id is not None:
            borrower = await lending.member_as_borrower(session, access.workspace_id, access.user_id)
        else:
            borrower = lending.Borrower()
        item = await services.items.check_out_item(
            session, access.workspace_id, item_id, borrower=borrower, due_on=due_on, quantity=data.quantity
        )
    except (ItemError, LoanError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    await services.item_search.used(session, access.workspace_id, _searcher(access), item_id, "check_out")
    return _show([item], access)[0]


@router.post("/items/{item_id}/check-in", response_model=ItemOut)
async def check_in_item(
    item_id: int,
    data: ItemCheckIn,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(get_access),
):
    """Borrowers can only return what they have, to where it came from."""
    if access.is_borrower and (data.area is not None or data.container is not None or data.bin is not None):
        raise HTTPException(status_code=403, detail="Put it back where it came from. Only members can move things.")
    try:
        item = await services.items.check_in_item(
            session,
            access.workspace_id,
            item_id,
            area=data.area,
            container=data.container,
            bin=data.bin,
            loan_id=data.loan_id,
            quantity=data.quantity,
            only_from_user_id=access.user_id if access.is_borrower else None,
        )
    except ItemError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    await services.item_search.used(session, access.workspace_id, _searcher(access), item_id, "check_in")
    return _show([item], access)[0]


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
    access: Access = Depends(get_access),
):
    return await services.items.search_autocomplete(session, access.workspace_id, q, limit)


@router.post("/search/clicks", status_code=202)
async def record_search_click(
    click: SearchClick,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(get_access),
):
    """Says which result of a search was opened, so that search gets better."""
    await services.item_search.clicked(
        session, access.workspace_id, _searcher(access), click.search_id, click.item_id
    )
    return {"message": "Thanks"}
