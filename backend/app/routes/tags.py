from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.workspace import Access, get_access
from ..database import get_session
from ..schemas import TagDetail, TagWithCount
from .viewing import show_items

router = APIRouter()


@router.get("/tags", response_model=list[TagWithCount])
async def get_tags(
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(get_access),
):
    return await services.tags.list_tags(session, access.workspace_id)


@router.get("/tags/{tag}", response_model=TagDetail)
async def get_tag_detail(
    tag: str,
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(get_access),
):
    detail = await services.tags.get_tag_detail(session, access.workspace_id, tag)
    if detail is None:
        raise HTTPException(status_code=404, detail="Tag not found")
    detail.items = show_items(detail.items, access)
    return detail
