from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.workspace import Access, get_access, get_current_workspace
from ..database import get_session
from ..schemas import AttachmentOut
from ..services.attachments import AttachmentError
from ..services.entitlements import EntitlementLimitError

router = APIRouter()

# Attachments are immutable once created (a new upload is a new attachment
# id) - safe for the browser to cache aggressively across page loads.
_CACHE_CONTROL = "private, max-age=31536000, immutable"


@router.post("/items/{item_id}/attachments", response_model=AttachmentOut)
async def upload_item_attachment(
    item_id: int,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    item = await services.items.get_item(session, workspace_id, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")

    data = await file.read()
    try:
        attachment = await services.attachments.create_attachment(
            session, workspace_id, data, file.content_type, file.filename, item_id=item_id
        )
    except AttachmentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except EntitlementLimitError as exc:
        raise HTTPException(status_code=402, detail=str(exc))
    return services.attachments.to_attachment_out(attachment)


@router.post("/locations/{location_id}/attachments", response_model=AttachmentOut)
async def upload_location_attachment(
    location_id: int,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    location = await services.locations.get_location(session, workspace_id, location_id)
    if location is None:
        raise HTTPException(status_code=404, detail="Location not found")

    data = await file.read()
    try:
        attachment = await services.attachments.create_attachment(
            session, workspace_id, data, file.content_type, file.filename, location_id=location_id
        )
    except AttachmentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except EntitlementLimitError as exc:
        raise HTTPException(status_code=402, detail=str(exc))
    return services.attachments.to_attachment_out(attachment)


@router.get("/attachments/{attachment_id}/content")
async def get_attachment_content(
    attachment_id: int,
    size: Optional[str] = Query(None, pattern="^thumbnail$"),
    session: AsyncSession = Depends(get_session),
    access: Access = Depends(get_access),
):
    attachment = await services.attachments.get_attachment(session, access.workspace_id, attachment_id)
    if attachment is None:
        raise HTTPException(status_code=404, detail="Attachment not found")

    data = await services.attachments.get_attachment_bytes(attachment, thumbnail=(size == "thumbnail"))
    return Response(content=data, media_type=attachment.content_type, headers={"Cache-Control": _CACHE_CONTROL})


@router.delete("/attachments/{attachment_id}")
async def delete_attachment(
    attachment_id: int,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(get_current_workspace),
):
    deleted = await services.attachments.delete_attachment(session, workspace_id, attachment_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Attachment not found")
    return {"message": "Attachment deleted"}
