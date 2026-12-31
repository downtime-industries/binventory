from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.admin import require_admin
from ..database import get_session
from ..schemas import AdminOverview, AdminUserList, AdminWorkspaceList

# Left out of the public API docs, and read-only.
router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)], include_in_schema=False)


@router.get("/overview", response_model=AdminOverview)
async def overview(session: AsyncSession = Depends(get_session)):
    return await services.admin.get_overview(session)


@router.get("/users", response_model=AdminUserList)
async def list_users(
    search: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
):
    return await services.admin.list_users(session, search, skip, limit)


@router.get("/workspaces", response_model=AdminWorkspaceList)
async def list_workspaces(
    search: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
):
    return await services.admin.list_workspaces(session, search, skip, limit)
