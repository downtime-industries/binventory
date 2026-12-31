import asyncio
import logging
import secrets
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import imaging
from ..core.config import MAX_ATTACHMENT_SIZE_BYTES
from ..models import Attachment
from ..schemas import AttachmentOut
from ..storage import get_storage_backend
from . import search_index
from .entitlements import EntitlementLimitError, get_effective_entitlements

logger = logging.getLogger(__name__)

_EXTENSION_BY_CONTENT_TYPE = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}


class AttachmentError(ValueError):
    pass


def _workspace_prefix(workspace_id: int) -> str:
    return f"workspaces/{workspace_id}/"


def _new_storage_key(workspace_id: int, content_type: str) -> str:
    ext = _EXTENSION_BY_CONTENT_TYPE.get(content_type, "")
    return f"{_workspace_prefix(workspace_id)}attachments/{secrets.token_hex(16)}{ext}"


async def _total_storage_bytes(session: AsyncSession, workspace_id: int) -> int:
    stmt = select(func.coalesce(func.sum(Attachment.size_bytes), 0)).where(Attachment.workspace_id == workspace_id)
    return (await session.execute(stmt)).scalar_one()


def to_attachment_out(attachment: Attachment) -> AttachmentOut:
    return AttachmentOut(
        id=attachment.id,
        content_type=attachment.content_type,
        size_bytes=attachment.size_bytes,
        width=attachment.width,
        height=attachment.height,
        original_filename=attachment.original_filename,
        created_at=attachment.created_at,
        url=f"/api/attachments/{attachment.id}/content",
        thumbnail_url=f"/api/attachments/{attachment.id}/content?size=thumbnail",
    )


async def create_attachment(
    session: AsyncSession,
    workspace_id: int,
    data: bytes,
    content_type: Optional[str],
    original_filename: Optional[str],
    item_id: Optional[int] = None,
    location_id: Optional[int] = None,
) -> Attachment:
    if len(data) > MAX_ATTACHMENT_SIZE_BYTES:
        raise AttachmentError(f"File too large - max {MAX_ATTACHMENT_SIZE_BYTES // (1024 * 1024)}MB")

    try:
        processed = imaging.process_upload(data, content_type)
    except imaging.InvalidImageError as exc:
        raise AttachmentError(str(exc)) from exc

    effective = await get_effective_entitlements(session, workspace_id)
    if effective.storage_quota_bytes is not None:
        new_size = len(processed.display_bytes)
        current_total = await _total_storage_bytes(session, workspace_id)
        if current_total + new_size > effective.storage_quota_bytes:
            raise EntitlementLimitError(
                "This upload would exceed the workspace's storage quota for its current plan."
            )

    storage_key = _new_storage_key(workspace_id, processed.content_type)
    thumbnail_storage_key = _new_storage_key(workspace_id, processed.content_type)

    backend = get_storage_backend()
    await backend.put(storage_key, processed.display_bytes, processed.content_type)
    try:
        await backend.put(thumbnail_storage_key, processed.thumbnail_bytes, processed.content_type)
    except Exception:
        # Don't leave an orphaned display image if the thumbnail write fails.
        await backend.delete(storage_key)
        raise

    attachment = Attachment(
        workspace_id=workspace_id,
        item_id=item_id,
        location_id=location_id,
        storage_key=storage_key,
        thumbnail_storage_key=thumbnail_storage_key,
        content_type=processed.content_type,
        size_bytes=len(processed.display_bytes),
        width=processed.width,
        height=processed.height,
        original_filename=original_filename,
    )
    session.add(attachment)
    if item_id is not None:
        await search_index.queue(session, [item_id])
    await session.commit()
    return attachment


async def get_attachment(session: AsyncSession, workspace_id: int, attachment_id: int) -> Optional[Attachment]:
    stmt = select(Attachment).where(
        Attachment.id == attachment_id, Attachment.workspace_id == workspace_id
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def list_attachments_for_item(session: AsyncSession, workspace_id: int, item_id: int) -> list[Attachment]:
    stmt = (
        select(Attachment)
        .where(Attachment.workspace_id == workspace_id, Attachment.item_id == item_id)
        .order_by(Attachment.created_at)
    )
    return list((await session.execute(stmt)).scalars().all())


async def list_attachments_for_location(
    session: AsyncSession, workspace_id: int, location_id: int
) -> list[Attachment]:
    stmt = (
        select(Attachment)
        .where(Attachment.workspace_id == workspace_id, Attachment.location_id == location_id)
        .order_by(Attachment.created_at)
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_attachment_bytes(attachment: Attachment, thumbnail: bool = False) -> bytes:
    backend = get_storage_backend()
    key = attachment.thumbnail_storage_key if thumbnail else attachment.storage_key
    return await backend.get(key)


async def read_files(keys: list[str]) -> dict[str, bytes]:
    """Many stored files at once, by storage key. One that can't be read is
    left out."""
    backend = get_storage_backend()
    slots = asyncio.Semaphore(8)

    async def read(key: str) -> Optional[bytes]:
        async with slots:
            try:
                return await backend.get(key)
            except Exception:
                logger.warning("Stored file %s couldn't be read", key, exc_info=True)
                return None

    found = await asyncio.gather(*(read(key) for key in keys))
    return {key: data for key, data in zip(keys, found) if data is not None}


async def delete_attachment(session: AsyncSession, workspace_id: int, attachment_id: int) -> bool:
    attachment = await get_attachment(session, workspace_id, attachment_id)
    if attachment is None:
        return False

    await delete_files([attachment])

    await session.delete(attachment)
    if attachment.item_id is not None:
        await search_index.queue(session, [attachment.item_id])
    await session.commit()
    return True


async def delete_files(attachments: list[Attachment]) -> None:
    """Deleting an item or location takes its attachment rows with it, but
    not the photos themselves, so its caller has to do this first."""
    if not attachments:
        return
    backend = get_storage_backend()
    for attachment in attachments:
        await backend.delete(attachment.storage_key)
        await backend.delete(attachment.thumbnail_storage_key)


async def delete_workspace_files(workspace_id: int) -> None:
    """Everything stored for the workspace, including files whose attachment
    row is already gone."""
    await get_storage_backend().delete_prefix(_workspace_prefix(workspace_id))
