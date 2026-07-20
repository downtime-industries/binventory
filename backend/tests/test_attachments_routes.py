"""Exercises attachment upload/content/delete through the real FastAPI
request pipeline - multipart parsing, get_current_workspace enforcement,
and the actual byte-streaming response.
"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.auth.oauth import get_current_user
from app.database import get_session
from app.main import app
from app.services import entitlements as entitlements_service
from tests.image_helpers import make_jpeg


@pytest.fixture
async def client(session, storage_backend):
    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_current_user] = lambda: "alice"
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _create_item(client) -> int:
    resp = await client.post("/api/items", json={"name": "Hammer"})
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


async def test_upload_get_and_delete_item_attachment(client, workspace_id):
    item_id = await _create_item(client)

    upload_resp = await client.post(
        f"/api/items/{item_id}/attachments",
        files={"file": ("photo.jpg", make_jpeg(), "image/jpeg")},
    )
    assert upload_resp.status_code == 200, upload_resp.text
    attachment = upload_resp.json()
    assert attachment["content_type"] == "image/jpeg"

    item_resp = await client.get(f"/api/items/{item_id}")
    assert len(item_resp.json()["attachments"]) == 1

    content_resp = await client.get(f"/api/attachments/{attachment['id']}/content")
    assert content_resp.status_code == 200
    assert content_resp.headers["content-type"] == "image/jpeg"

    thumb_resp = await client.get(f"/api/attachments/{attachment['id']}/content?size=thumbnail")
    assert thumb_resp.status_code == 200
    assert len(thumb_resp.content) < len(content_resp.content)

    delete_resp = await client.delete(f"/api/attachments/{attachment['id']}")
    assert delete_resp.status_code == 200

    gone_resp = await client.get(f"/api/attachments/{attachment['id']}/content")
    assert gone_resp.status_code == 404


async def test_upload_rejects_non_image(client, workspace_id):
    item_id = await _create_item(client)
    resp = await client.post(
        f"/api/items/{item_id}/attachments",
        files={"file": ("notes.txt", b"just text", "text/plain")},
    )
    assert resp.status_code == 400


async def test_upload_to_nonexistent_item_404s(client, workspace_id):
    resp = await client.post(
        "/api/items/999999/attachments",
        files={"file": ("photo.jpg", make_jpeg(), "image/jpeg")},
    )
    assert resp.status_code == 404


async def test_upload_rejected_with_402_when_storage_quota_exceeded(client, session, workspace_id):
    item_id = await _create_item(client)
    await entitlements_service.set_entitlements(
        session, workspace_id, plan_name="solo", max_members=None, mcp_enabled=True, storage_quota_bytes=10
    )

    resp = await client.post(
        f"/api/items/{item_id}/attachments",
        files={"file": ("photo.jpg", make_jpeg(), "image/jpeg")},
    )
    assert resp.status_code == 402


async def test_upload_location_attachment(client, workspace_id):
    loc_resp = await client.post("/api/locations", json={"name": "Garage", "type": "area"})
    location_id = loc_resp.json()["id"]

    upload_resp = await client.post(
        f"/api/locations/{location_id}/attachments",
        files={"file": ("shelf.jpg", make_jpeg(), "image/jpeg")},
    )
    assert upload_resp.status_code == 200

    detail_resp = await client.get(f"/api/locations/{location_id}")
    assert len(detail_resp.json()["attachments"]) == 1


async def test_attachment_content_requires_auth(client, workspace_id):
    item_id = await _create_item(client)
    upload_resp = await client.post(
        f"/api/items/{item_id}/attachments",
        files={"file": ("photo.jpg", make_jpeg(), "image/jpeg")},
    )
    attachment_id = upload_resp.json()["id"]

    app.dependency_overrides.pop(get_current_user, None)
    resp = await client.get(f"/api/attachments/{attachment_id}/content")
    assert resp.status_code == 401


async def test_cross_workspace_attachment_access_404s(client, session, workspace_id, other_workspace_id):
    """A genuine *member* of another workspace still can't reach this one's
    attachment - isolates the attachment-scoping check itself, not just
    the membership check (already covered by test_workspace_routes.py)."""
    from app.models import Membership, MembershipRole, User

    # With two workspaces already in existence (workspace_id AND
    # other_workspace_id, both from fixtures), the auto-bootstrap-into-the-
    # sole-workspace convenience doesn't fire - alice needs an explicit
    # membership here rather than relying on it.
    alice = User(username="alice")
    session.add(alice)
    await session.flush()
    session.add(Membership(user_id=alice.id, workspace_id=workspace_id, role=MembershipRole.owner))
    await session.commit()

    item_id = await _create_item(client)
    upload_resp = await client.post(
        f"/api/items/{item_id}/attachments",
        files={"file": ("photo.jpg", make_jpeg(), "image/jpeg")},
    )
    attachment_id = upload_resp.json()["id"]

    bob = User(username="bob")
    session.add(bob)
    await session.flush()
    session.add(Membership(user_id=bob.id, workspace_id=other_workspace_id, role=MembershipRole.owner))
    await session.commit()

    app.dependency_overrides[get_current_user] = lambda: "bob"
    resp = await client.get(
        f"/api/attachments/{attachment_id}/content", headers={"X-Workspace-Id": str(other_workspace_id)}
    )
    assert resp.status_code == 404
