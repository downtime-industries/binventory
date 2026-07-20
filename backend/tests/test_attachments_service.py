import pytest

from app.schemas import ItemCreate
from app.services import attachments as attachments_service
from app.services import entitlements as entitlements_service
from app.services import items as items_service
from app.services import locations as locations_service
from app.services.attachments import AttachmentError
from app.services.entitlements import EntitlementLimitError
from app.services.locations import LocationType
from tests.image_helpers import make_jpeg


async def test_create_attachment_for_item(session, workspace_id, storage_backend):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer"))

    attachment = await attachments_service.create_attachment(
        session, workspace_id, make_jpeg(), "image/jpeg", "photo.jpg", item_id=item.id
    )

    assert attachment.item_id == item.id
    assert attachment.location_id is None
    assert attachment.content_type == "image/jpeg"
    assert attachment.width > 0 and attachment.height > 0

    # Actually stored, not just a DB row.
    stored = await storage_backend.get(attachment.storage_key)
    assert len(stored) == attachment.size_bytes


async def test_create_attachment_for_location(session, workspace_id, storage_backend):
    location = await locations_service.create_location(session, workspace_id, "Garage", LocationType.area, None)

    attachment = await attachments_service.create_attachment(
        session, workspace_id, make_jpeg(), "image/jpeg", "shelf.jpg", location_id=location.id
    )

    assert attachment.location_id == location.id
    assert attachment.item_id is None


async def test_rejects_oversized_upload(session, workspace_id, storage_backend, monkeypatch):
    monkeypatch.setattr("app.services.attachments.MAX_ATTACHMENT_SIZE_BYTES", 10)
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer"))

    with pytest.raises(AttachmentError):
        await attachments_service.create_attachment(
            session, workspace_id, make_jpeg(), "image/jpeg", "photo.jpg", item_id=item.id
        )


async def test_rejects_invalid_image(session, workspace_id, storage_backend):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer"))

    with pytest.raises(AttachmentError):
        await attachments_service.create_attachment(
            session, workspace_id, b"not an image", "image/jpeg", "photo.jpg", item_id=item.id
        )


async def test_get_attachment_bytes_original_and_thumbnail_differ(session, workspace_id, storage_backend):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer"))
    attachment = await attachments_service.create_attachment(
        session, workspace_id, make_jpeg(width=2000, height=1500), "image/jpeg", "photo.jpg", item_id=item.id
    )

    original = await attachments_service.get_attachment_bytes(attachment, thumbnail=False)
    thumb = await attachments_service.get_attachment_bytes(attachment, thumbnail=True)
    assert original != thumb
    assert len(thumb) < len(original)


async def test_delete_attachment_removes_row_and_storage(session, workspace_id, storage_backend):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer"))
    attachment = await attachments_service.create_attachment(
        session, workspace_id, make_jpeg(), "image/jpeg", "photo.jpg", item_id=item.id
    )
    storage_key = attachment.storage_key
    thumbnail_key = attachment.thumbnail_storage_key

    deleted = await attachments_service.delete_attachment(session, workspace_id, attachment.id)
    assert deleted is True

    assert await attachments_service.get_attachment(session, workspace_id, attachment.id) is None
    with pytest.raises(FileNotFoundError):
        await storage_backend.get(storage_key)
    with pytest.raises(FileNotFoundError):
        await storage_backend.get(thumbnail_key)


async def test_delete_attachment_not_found_returns_false(session, workspace_id, storage_backend):
    assert await attachments_service.delete_attachment(session, workspace_id, 999999) is False


async def test_item_out_embeds_its_attachments(session, workspace_id, storage_backend):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer"))
    await attachments_service.create_attachment(
        session, workspace_id, make_jpeg(), "image/jpeg", "photo.jpg", item_id=item.id
    )

    fetched = await items_service.get_item(session, workspace_id, item.id)
    assert len(fetched.attachments) == 1
    assert fetched.attachments[0].url == f"/api/attachments/{fetched.attachments[0].id}/content"


async def test_location_detail_embeds_its_attachments(session, workspace_id, storage_backend):
    location = await locations_service.create_location(session, workspace_id, "Garage", LocationType.area, None)
    await attachments_service.create_attachment(
        session, workspace_id, make_jpeg(), "image/jpeg", "shelf.jpg", location_id=location.id
    )

    detail = await locations_service.get_location_detail(session, workspace_id, location.id)
    assert len(detail.attachments) == 1


async def test_attachments_are_workspace_isolated(session, workspace_id, other_workspace_id, storage_backend):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer"))
    attachment = await attachments_service.create_attachment(
        session, workspace_id, make_jpeg(), "image/jpeg", "photo.jpg", item_id=item.id
    )

    assert await attachments_service.get_attachment(session, other_workspace_id, attachment.id) is None
    assert await attachments_service.delete_attachment(session, other_workspace_id, attachment.id) is False

    # Untouched from its own workspace's perspective.
    still_there = await attachments_service.get_attachment(session, workspace_id, attachment.id)
    assert still_there is not None


# --- Entitlement enforcement (Phase 8) ---


async def _set_storage_quota(session, workspace_id, storage_quota_bytes):
    await entitlements_service.set_entitlements(
        session,
        workspace_id,
        plan_name="solo",
        max_members=None,
        mcp_enabled=True,
        storage_quota_bytes=storage_quota_bytes,
    )


async def test_create_attachment_rejects_when_storage_quota_exceeded(session, workspace_id, storage_backend):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer"))
    await _set_storage_quota(session, workspace_id, storage_quota_bytes=10)

    with pytest.raises(EntitlementLimitError):
        await attachments_service.create_attachment(
            session, workspace_id, make_jpeg(), "image/jpeg", "photo.jpg", item_id=item.id
        )

    assert await attachments_service.list_attachments_for_item(session, workspace_id, item.id) == []


async def test_create_attachment_allowed_when_within_quota(session, workspace_id, storage_backend):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer"))
    await _set_storage_quota(session, workspace_id, storage_quota_bytes=10_000_000)

    attachment = await attachments_service.create_attachment(
        session, workspace_id, make_jpeg(), "image/jpeg", "photo.jpg", item_id=item.id
    )
    assert attachment is not None


async def test_create_attachment_quota_accounts_for_existing_attachments(session, workspace_id, storage_backend):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer"))
    first = await attachments_service.create_attachment(
        session, workspace_id, make_jpeg(), "image/jpeg", "photo1.jpg", item_id=item.id
    )

    # Room for the first upload plus a little, but not two full copies of it.
    await _set_storage_quota(session, workspace_id, storage_quota_bytes=int(first.size_bytes * 1.5))

    with pytest.raises(EntitlementLimitError):
        await attachments_service.create_attachment(
            session, workspace_id, make_jpeg(), "image/jpeg", "photo2.jpg", item_id=item.id
        )


async def test_create_attachment_unlimited_when_no_entitlements_row(session, workspace_id, storage_backend):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer"))
    attachment = await attachments_service.create_attachment(
        session, workspace_id, make_jpeg(width=3000, height=2000), "image/jpeg", "photo.jpg", item_id=item.id
    )
    assert attachment is not None


async def test_create_attachment_does_not_write_to_storage_when_quota_exceeded(
    session, workspace_id, storage_backend, monkeypatch
):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer"))
    await _set_storage_quota(session, workspace_id, storage_quota_bytes=10)

    put_calls = []
    original_put = storage_backend.put

    async def _tracking_put(*args, **kwargs):
        put_calls.append(args)
        return await original_put(*args, **kwargs)

    monkeypatch.setattr(storage_backend, "put", _tracking_put)

    with pytest.raises(EntitlementLimitError):
        await attachments_service.create_attachment(
            session, workspace_id, make_jpeg(), "image/jpeg", "photo.jpg", item_id=item.id
        )

    assert put_calls == []
