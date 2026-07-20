"""Exercises MCP credential create/list/revoke through the real FastAPI
request pipeline - require_owner's 403s and workspace-scoping are
dependency-injection wiring the service-layer tests don't touch directly.
"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import get_session
from app.main import app
from app.services import entitlements as entitlements_service


@pytest.fixture
async def client(session):
    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _register(client, email, password="correct-horse-1") -> str:
    resp = await client.post("/api/auth/register", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def test_owner_can_create_list_and_revoke_credential(client, workspace_id):
    owner_token = await _register(client, "alice@example.com")

    create_resp = await client.post(
        "/api/mcp-credentials",
        headers=_auth(owner_token),
        json={"name": "Claude Desktop", "scope": "read_write"},
    )
    assert create_resp.status_code == 200, create_resp.text
    created = create_resp.json()
    assert created["token"].startswith("bvmcp_")
    assert created["token_prefix"] == created["token"][: len(created["token_prefix"])]
    assert created["scope"] == "read_write"
    assert created["last_used_at"] is None

    list_resp = await client.get("/api/mcp-credentials", headers=_auth(owner_token))
    assert list_resp.status_code == 200
    listed = list_resp.json()
    assert len(listed) == 1
    assert listed[0]["id"] == created["id"]
    assert "token" not in listed[0]  # raw token is never returned again

    revoke_resp = await client.delete(f"/api/mcp-credentials/{created['id']}", headers=_auth(owner_token))
    assert revoke_resp.status_code == 200

    list_after_resp = await client.get("/api/mcp-credentials", headers=_auth(owner_token))
    assert list_after_resp.json() == []


async def test_create_credential_blocked_when_mcp_disabled_by_plan(client, session, workspace_id):
    owner_token = await _register(client, "alice@example.com")
    await entitlements_service.set_entitlements(
        session, workspace_id, plan_name="free", max_members=None, mcp_enabled=False, storage_quota_bytes=None
    )

    create_resp = await client.post(
        "/api/mcp-credentials",
        headers=_auth(owner_token),
        json={"name": "Claude Desktop", "scope": "read_write"},
    )
    assert create_resp.status_code == 402


async def test_revoke_unknown_credential_404s(client, workspace_id):
    owner_token = await _register(client, "alice@example.com")
    resp = await client.delete("/api/mcp-credentials/999999", headers=_auth(owner_token))
    assert resp.status_code == 404


async def test_non_owner_member_cannot_manage_credentials(client, workspace_id):
    owner_token = await _register(client, "alice@example.com")

    invite_resp = await client.post(
        "/api/invitations", headers=_auth(owner_token), json={"email": "carol@example.com"}
    )
    invite_token = invite_resp.json()["token"]
    accept_resp = await client.post(
        f"/api/invitations/{invite_token}/accept", json={"password": "another-pw-1"}
    )
    member_token = accept_resp.json()["access_token"]

    create_resp = await client.post(
        "/api/mcp-credentials", headers=_auth(member_token), json={"name": "agent"}
    )
    assert create_resp.status_code == 403

    list_resp = await client.get("/api/mcp-credentials", headers=_auth(member_token))
    assert list_resp.status_code == 403


async def test_credential_from_one_workspace_not_visible_or_revocable_from_another(
    client, session, workspace_id, other_workspace_id
):
    from sqlalchemy import select

    from app.models import Membership, MembershipRole, User

    alice_token = await _register(client, "alice@example.com")

    # bob self-registers into other_workspace_id via the normal bootstrap
    # rule (second registrant on a fresh install gets their own workspace) -
    # but since two workspaces already exist by the time bob registers,
    # bootstrap won't auto-assign him anywhere, so attach him explicitly.
    bob_token = await _register(client, "bob@example.com")
    bob = (await session.execute(select(User).where(User.email == "bob@example.com"))).scalar_one()
    session.add(Membership(user_id=bob.id, workspace_id=other_workspace_id, role=MembershipRole.owner))
    await session.commit()

    alice_create_resp = await client.post(
        "/api/mcp-credentials",
        headers=_auth(alice_token),
        json={"name": "alice-agent"},
    )
    alice_credential_id = alice_create_resp.json()["id"]

    bob_headers = {**_auth(bob_token), "X-Workspace-Id": str(other_workspace_id)}
    bob_list_resp = await client.get("/api/mcp-credentials", headers=bob_headers)
    assert bob_list_resp.json() == []

    bob_revoke_resp = await client.delete(f"/api/mcp-credentials/{alice_credential_id}", headers=bob_headers)
    assert bob_revoke_resp.status_code == 404
