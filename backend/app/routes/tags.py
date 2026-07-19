from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.workspace import get_current_workspace
from ..database import get_session
from ..schemas import TagDetail, TagWithCount

router = APIRouter()


@router.get("/tags", response_model=list[TagWithCount])
async def get_tags(
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    return await services.tags.list_tags(session, workspace_id)


@router.get("/tags/{tag}", response_model=TagDetail)
async def get_tag_detail(
    tag: str,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    detail = await services.tags.get_tag_detail(session, workspace_id, tag)
    if detail is None:
        raise HTTPException(status_code=404, detail="Tag not found")
    return detail
