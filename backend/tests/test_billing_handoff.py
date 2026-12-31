"""Exercises the "Billing" nav link's handoff token - proves who's logged
in to the separate marketing/billing site without sharing this app's own
session token or trusting a self-reported email.
"""

import base64
import hashlib
import hmac
import json

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import get_session
from app.main import app
from app.models import Membership, MembershipRole
from app.services.workspaces import get_user_by_email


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


def _decode(token: str, secret: str) -> dict:
    payload_b64, signature = token.split(".")
    expected = hmac.new(secret.encode(), payload_b64.encode(), hashlib.sha256).hexdigest()
    assert hmac.compare_digest(expected, signature)
    padded = payload_b64 + "=" * (-len(payload_b64) % 4)
    return json.loads(base64.urlsafe_b64decode(padded))


async def test_billing_token_requires_auth(client):
    resp = await client.get("/api/auth/billing-token")
    assert resp.status_code == 401


async def test_billing_token_disabled_by_default(client):
    """Unset BILLING_HANDOFF_SECRET (every self-hosted install) must fail
    closed, not silently issue an unsigned or weakly-signed token."""
    token = await _register(client, "alice@example.com")
    resp = await client.get("/api/auth/billing-token", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 501


async def test_billing_token_carries_the_caller_and_workspace(client, monkeypatch):
    monkeypatch.setattr("app.routes.auth.BILLING_HANDOFF_SECRET", "test-handoff-secret")
    monkeypatch.setattr("app.auth.billing_handoff.BILLING_HANDOFF_SECRET", "test-handoff-secret")

    token = await _register(client, "bob@example.com")
    resp = await client.get("/api/auth/billing-token", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.text

    handoff_token = resp.json()["token"]
    payload = _decode(handoff_token, "test-handoff-secret")
    assert payload["email"] == "bob@example.com"
    assert payload["exp"] > 0

    workspaces = await client.get("/api/workspaces", headers={"Authorization": f"Bearer {token}"})
    workspace = workspaces.json()[0]["workspace"]
    assert (payload["workspace_id"], payload["workspace_name"]) == (workspace["id"], workspace["name"])


async def test_only_the_owner_gets_a_billing_token(client, session, monkeypatch):
    """The token can change a workspace's plan and open its invoices."""
    monkeypatch.setattr("app.routes.auth.BILLING_HANDOFF_SECRET", "test-handoff-secret")
    monkeypatch.setattr("app.auth.billing_handoff.BILLING_HANDOFF_SECRET", "test-handoff-secret")

    owner = {"Authorization": f"Bearer {await _register(client, 'owner@example.com')}"}
    member = {"Authorization": f"Bearer {await _register(client, 'member@example.com')}"}
    stranger = {"Authorization": f"Bearer {await _register(client, 'stranger@example.com')}"}
    workspace_id = (await client.get("/api/workspaces", headers=owner)).json()[0]["workspace"]["id"]
    user = await get_user_by_email(session, "member@example.com")
    session.add(Membership(user_id=user.id, workspace_id=workspace_id, role=MembershipRole.member))
    await session.commit()

    chosen = {"X-Workspace-Id": str(workspace_id)}
    assert (await client.get("/api/auth/billing-token", headers=owner | chosen)).status_code == 200
    assert (await client.get("/api/auth/billing-token", headers=member | chosen)).status_code == 403
    assert (await client.get("/api/auth/billing-token", headers=stranger | chosen)).status_code == 404


async def test_billing_token_signature_rejects_wrong_secret(client, monkeypatch):
    monkeypatch.setattr("app.routes.auth.BILLING_HANDOFF_SECRET", "test-handoff-secret")
    monkeypatch.setattr("app.auth.billing_handoff.BILLING_HANDOFF_SECRET", "test-handoff-secret")

    token = await _register(client, "carol@example.com")
    resp = await client.get("/api/auth/billing-token", headers={"Authorization": f"Bearer {token}"})
    handoff_token = resp.json()["token"]

    with pytest.raises(AssertionError):
        _decode(handoff_token, "a-different-secret")
