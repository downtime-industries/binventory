"""Exercises registration/login/invitations through the real FastAPI request
pipeline - require_owner's 403s and get_current_user_optional's dual
authenticated/anonymous behavior are dependency-injection wiring that the
service-layer tests (test_auth_service.py, test_invitations_service.py)
don't touch directly.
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


async def test_register_then_login(client, workspace_id):
    token = await _register(client, "alice@example.com")
    resp = await client.get("/api/workspaces", headers=_auth(token))
    assert resp.status_code == 200
    assert resp.json()[0]["role"] == "owner"

    login_resp = await client.post(
        "/api/auth/login", json={"email": "alice@example.com", "password": "correct-horse-1"}
    )
    assert login_resp.status_code == 200
    assert "access_token" in login_resp.json()


async def test_login_rejects_wrong_password(client, workspace_id):
    await _register(client, "alice@example.com")
    resp = await client.post(
        "/api/auth/login", json={"email": "alice@example.com", "password": "totally-wrong"}
    )
    assert resp.status_code == 401


async def test_register_rejects_duplicate_email(client, workspace_id):
    await _register(client, "alice@example.com")
    resp = await client.post(
        "/api/auth/register", json={"email": "alice@example.com", "password": "another-pw-1"}
    )
    assert resp.status_code == 400


async def test_invite_flow_end_to_end(client, workspace_id):
    owner_token = await _register(client, "alice@example.com")

    invite_resp = await client.post(
        "/api/invitations", headers=_auth(owner_token), json={"email": "carol@example.com"}
    )
    assert invite_resp.status_code == 200
    invite_token = invite_resp.json()["token"]

    preview_resp = await client.get(f"/api/invitations/{invite_token}")
    assert preview_resp.status_code == 200
    assert preview_resp.json() == {
        "workspace_name": preview_resp.json()["workspace_name"],
        "email": "carol@example.com",
        "role": "member",
        "valid": True,
        "account_exists": False,
    }

    accept_resp = await client.post(
        f"/api/invitations/{invite_token}/accept", json={"password": "carols-secret-1"}
    )
    assert accept_resp.status_code == 200
    carol_token = accept_resp.json()["access_token"]

    members_resp = await client.get("/api/members", headers=_auth(owner_token))
    assert members_resp.status_code == 200
    roles = {m["email"]: m["role"] for m in members_resp.json()}
    assert roles == {"alice@example.com": "owner", "carol@example.com": "member"}

    # Carol lands in the workspace she was invited to, automatically.
    carol_workspaces = await client.get("/api/workspaces", headers=_auth(carol_token))
    assert carol_workspaces.json()[0]["role"] == "member"


async def test_invite_rejected_with_402_when_at_member_limit(client, session, workspace_id):
    owner_token = await _register(client, "alice@example.com")
    workspaces_resp = await client.get("/api/workspaces", headers=_auth(owner_token))
    alice_workspace_id = workspaces_resp.json()[0]["workspace"]["id"]

    # Alice alone already fills a 1-member cap.
    await entitlements_service.set_entitlements(
        session, alice_workspace_id, plan_name="solo", max_members=1, mcp_enabled=True, storage_quota_bytes=None
    )

    invite_resp = await client.post(
        "/api/invitations", headers=_auth(owner_token), json={"email": "carol@example.com"}
    )
    assert invite_resp.status_code == 402


async def test_authenticated_accept_attaches_current_account(client, workspace_id):
    owner_token = await _register(client, "alice@example.com")
    bob_token = await _register(client, "bob@example.com")  # owns his own separate workspace

    invite_resp = await client.post(
        "/api/invitations", headers=_auth(owner_token), json={"email": "bob@example.com"}
    )
    invite_token = invite_resp.json()["token"]

    accept_resp = await client.post(
        f"/api/invitations/{invite_token}/accept", headers=_auth(bob_token), json={}
    )
    assert accept_resp.status_code == 200

    bob_workspaces = await client.get("/api/workspaces", headers=_auth(bob_token))
    assert len(bob_workspaces.json()) == 2


async def test_member_cannot_invite_or_remove_members(client, workspace_id):
    owner_token = await _register(client, "alice@example.com")
    invite_resp = await client.post(
        "/api/invitations", headers=_auth(owner_token), json={"email": "carol@example.com"}
    )
    invite_token = invite_resp.json()["token"]
    accept_resp = await client.post(
        f"/api/invitations/{invite_token}/accept", json={"password": "carols-secret-1"}
    )
    carol_token = accept_resp.json()["access_token"]

    forbidden_invite = await client.post(
        "/api/invitations", headers=_auth(carol_token), json={"email": "dave@example.com"}
    )
    assert forbidden_invite.status_code == 403

    members = await client.get("/api/members", headers=_auth(owner_token))
    owner_id = next(m["user_id"] for m in members.json() if m["email"] == "alice@example.com")

    forbidden_remove = await client.delete(f"/api/members/{owner_id}", headers=_auth(carol_token))
    assert forbidden_remove.status_code == 403


async def test_invalid_invitation_token_404s(client, workspace_id):
    resp = await client.get("/api/invitations/not-a-real-token")
    assert resp.status_code == 404


async def test_accept_without_password_or_auth_is_rejected(client, workspace_id):
    owner_token = await _register(client, "alice@example.com")
    invite_resp = await client.post(
        "/api/invitations", headers=_auth(owner_token), json={"email": "carol@example.com"}
    )
    invite_token = invite_resp.json()["token"]

    resp = await client.post(f"/api/invitations/{invite_token}/accept", json={})
    assert resp.status_code == 400


async def test_github_is_only_offered_when_set_up(client, monkeypatch):
    monkeypatch.setattr("app.auth.oauth.GITHUB_CLIENT_ID", "")
    assert (await client.get("/api/auth/methods")).json() == {"github": False}
    assert (await client.get("/api/auth/login")).status_code == 404

    monkeypatch.setattr("app.auth.oauth.GITHUB_CLIENT_ID", "id")
    monkeypatch.setattr("app.auth.oauth.GITHUB_CLIENT_SECRET", "secret")
    assert (await client.get("/api/auth/methods")).json() == {"github": True}
    assert (await client.get("/api/auth/login")).status_code == 302
