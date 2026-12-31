from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.desk import get_desk
from ..auth.two_factor import qr_image
from ..auth.workspace import get_current_workspace, require_owner
from ..core import config
from ..database import get_session
from ..models import Desk, Workspace
from ..schemas import (
    DeskCheckIn,
    DeskCheckOut,
    DeskCreate,
    DeskCreated,
    DeskInfo,
    DeskItem,
    DeskOut,
    DeskPerson,
    ItemOut,
    PersonCreate,
    PersonOut,
)
from ..services.desks import DeskError
from ..services.items import ItemError
from ..services.lending import LoanError

router = APIRouter()

Id = Annotated[int, Path(ge=1, le=2**31 - 1)]
SEARCH_LIMIT = 20


# --- Setting it up ---


@router.get("/desks", response_model=list[DeskOut])
async def list_desks(session: AsyncSession = Depends(get_session), workspace_id: int = Depends(require_owner)):
    return await services.desks.list_desks(session, workspace_id)


@router.post("/desks", response_model=DeskCreated)
async def create_desk(
    data: DeskCreate, session: AsyncSession = Depends(get_session), workspace_id: int = Depends(require_owner)
):
    """Returns the link that turns a tablet into this front desk, once."""
    try:
        desk, token = await services.desks.create_desk(session, workspace_id, data.name)
    except DeskError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    # After the #, so it's never sent to a server and never lands in its logs.
    url = f"{config.FRONTEND_URL.rstrip('/')}/desk#{token}"
    return DeskCreated(**DeskOut.model_validate(desk).model_dump(), url=url, qr=qr_image(url))


@router.delete("/desks/{desk_id}")
async def delete_desk(
    desk_id: Id, session: AsyncSession = Depends(get_session), workspace_id: int = Depends(require_owner)
):
    if not await services.desks.delete_desk(session, workspace_id, desk_id):
        raise HTTPException(status_code=404, detail="Front desk not found")
    return {"message": "Front desk removed"}


@router.get("/people", response_model=list[PersonOut])
async def list_people(
    session: AsyncSession = Depends(get_session), workspace_id: int = Depends(get_current_workspace)
):
    """People who borrow without an account."""
    return await services.desks.list_people(session, workspace_id)


@router.post("/people", response_model=PersonOut)
async def add_person(
    data: PersonCreate,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    try:
        return await services.desks.add_person(session, workspace_id, data.name)
    except DeskError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/people/{person_id}")
async def delete_person(
    person_id: Id,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    if not await services.desks.delete_person(session, workspace_id, person_id):
        raise HTTPException(status_code=404, detail="Person not found")
    return {"message": "Name removed"}


# --- What the tablet can do ---


def _searcher(desk: Desk) -> str:
    return services.item_search.searcher(desk.workspace_id, desk_id=desk.id)


def _found(item: ItemOut | None) -> DeskItem:
    if item is None:
        raise HTTPException(status_code=404, detail="That isn't in this inventory.")
    return services.desks.to_desk_item(item)


@router.get("/desk", response_model=DeskInfo)
async def get_desk_info(session: AsyncSession = Depends(get_session), desk: Desk = Depends(get_desk)):
    workspace = await session.get(Workspace, desk.workspace_id)
    # A new workspace is named after its owner's email address.
    return DeskInfo(name=desk.name, workspace_name=None if "@" in workspace.name else workspace.name)


@router.get("/desk/items", response_model=list[DeskItem])
async def find_items(
    search: str = Query(min_length=1, max_length=200),
    session: AsyncSession = Depends(get_session),
    desk: Desk = Depends(get_desk),
):
    ranking = await services.item_search.rank(session, desk.workspace_id, search, _searcher(desk))
    items, _ = await services.items.list_items(
        session, desk.workspace_id, search=search, limit=SEARCH_LIMIT, ranking=ranking
    )
    return [services.desks.to_desk_item(item) for item in items]


@router.get("/desk/items/{item_id}", response_model=DeskItem)
async def get_item(item_id: Id, session: AsyncSession = Depends(get_session), desk: Desk = Depends(get_desk)):
    return _found(await services.items.get_item(session, desk.workspace_id, item_id))


@router.get("/desk/people", response_model=list[DeskPerson])
async def list_names(session: AsyncSession = Depends(get_session), desk: Desk = Depends(get_desk)):
    return await services.desks.list_names(session, desk.workspace_id)


@router.post("/desk/people", response_model=DeskPerson)
async def add_name(
    data: PersonCreate, session: AsyncSession = Depends(get_session), desk: Desk = Depends(get_desk)
):
    try:
        person = await services.desks.add_person(session, desk.workspace_id, data.name)
    except DeskError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return DeskPerson(key=f"p{person.id}", name=person.name)


@router.post("/desk/items/{item_id}/check-out", response_model=DeskItem)
async def check_out(
    data: DeskCheckOut,
    item_id: Id,
    session: AsyncSession = Depends(get_session),
    desk: Desk = Depends(get_desk),
):
    """Due back when the workspace says, as for any borrower."""
    workspace_id = desk.workspace_id
    try:
        borrower = await services.desks.find_borrower(session, workspace_id, data.person)
        due_on = await services.lending.default_due_on(session, workspace_id)
        item = await services.items.check_out_item(
            session, workspace_id, item_id, borrower=borrower, due_on=due_on, quantity=data.quantity
        )
    except (ItemError, LoanError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await services.item_search.used(session, desk.workspace_id, _searcher(desk), item_id, "check_out")
    return _found(item)


@router.post("/desk/items/{item_id}/check-in", response_model=DeskItem)
async def check_in(
    data: DeskCheckIn,
    item_id: Id,
    session: AsyncSession = Depends(get_session),
    desk: Desk = Depends(get_desk),
):
    """Always back to where it came from."""
    try:
        item = await services.items.check_in_item(
            session, desk.workspace_id, item_id, loan_id=data.loan_id, quantity=data.quantity
        )
    except ItemError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await services.item_search.used(session, desk.workspace_id, _searcher(desk), item_id, "check_in")
    return _found(item)
