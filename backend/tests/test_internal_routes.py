"""Exercises the internal entitlements API - the one thing the private
billing control plane is allowed to call - through the real FastAPI request
pipeline. Nothing here uses a user credential; require_internal_token is a
shared secret, not a JWT.
"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import get_session
from app.main import app


@pytest.fixture
async def client(session, monkeypatch):
    monkeypatch.setattr("app.auth.internal.INTERNAL_API_TOKEN", "test-internal-secret")

    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


def _internal_headers() -> dict:
    return {"X-Internal-Token": "test-internal-secret"}


async def test_set_entitlements_requires_internal_token(client, workspace_id):
    resp = await client.put(f"/api/internal/workspaces/{workspace_id}/entitlements", json={"plan_name": "pro"})
    assert resp.status_code == 401


async def test_set_entitlements_rejects_wrong_token(client, workspace_id):
    resp = await client.put(
        f"/api/internal/workspaces/{workspace_id}/entitlements",
        headers={"X-Internal-Token": "wrong-secret"},
        json={"plan_name": "pro"},
    )
    assert resp.status_code == 401


async def test_set_entitlements_with_valid_token_succeeds(client, workspace_id):
    resp = await client.put(
        f"/api/internal/workspaces/{workspace_id}/entitlements",
        headers=_internal_headers(),
        json={"plan_name": "pro", "max_members": 5, "mcp_enabled": True, "storage_quota_bytes": 5_000_000_000,
              "autofill_monthly_limit": 100},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "plan_name": "pro",
        "max_members": 5,
        "mcp_enabled": True,
        "storage_quota_bytes": 5_000_000_000,
        "autofill_monthly_limit": 100,
    }


async def test_set_entitlements_404s_for_unknown_workspace(client):
    resp = await client.put(
        "/api/internal/workspaces/999999/entitlements",
        headers=_internal_headers(),
        json={"plan_name": "pro"},
    )
    assert resp.status_code == 404


async def test_clear_entitlements_requires_internal_token(client, workspace_id):
    resp = await client.delete(f"/api/internal/workspaces/{workspace_id}/entitlements")
    assert resp.status_code == 401


async def test_clear_entitlements_404s_when_nothing_set(client, workspace_id):
    resp = await client.delete(
        f"/api/internal/workspaces/{workspace_id}/entitlements", headers=_internal_headers()
    )
    assert resp.status_code == 404


async def test_clear_entitlements_succeeds_after_setting(client, workspace_id):
    await client.put(
        f"/api/internal/workspaces/{workspace_id}/entitlements",
        headers=_internal_headers(),
        json={"plan_name": "pro"},
    )
    resp = await client.delete(
        f"/api/internal/workspaces/{workspace_id}/entitlements", headers=_internal_headers()
    )
    assert resp.status_code == 200


async def test_internal_token_disabled_by_default(client, workspace_id, monkeypatch):
    """If INTERNAL_API_TOKEN is unset (every self-hosted install), the
    internal API must reject every request, even one that happens to send
    an empty token - fail closed, not open."""
    monkeypatch.setattr("app.auth.internal.INTERNAL_API_TOKEN", None)
    resp = await client.put(
        f"/api/internal/workspaces/{workspace_id}/entitlements",
        headers={"X-Internal-Token": ""},
        json={"plan_name": "pro"},
    )
    assert resp.status_code == 401
