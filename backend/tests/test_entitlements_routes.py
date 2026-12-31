"""Exercises the workspace-facing GET /api/entitlements through the real
FastAPI request pipeline - a normal user credential this time, unlike
test_internal_routes.py.
"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.auth.oauth import get_current_user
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


def _login_as(username: str) -> None:
    app.dependency_overrides[get_current_user] = lambda: username


async def test_get_entitlements_defaults_to_unlimited(client, workspace_id):
    _login_as("alice")
    resp = await client.get("/api/entitlements")
    assert resp.status_code == 200
    assert resp.json() == {
        "plan_name": "self-hosted",
        "max_members": None,
        "mcp_enabled": True,
        "storage_quota_bytes": None,
        "autofill_monthly_limit": None,
    }


async def test_get_entitlements_reflects_assigned_plan(client, session, workspace_id):
    await entitlements_service.set_entitlements(
        session, workspace_id, plan_name="pro", max_members=5, mcp_enabled=True, storage_quota_bytes=None
    )
    _login_as("alice")
    resp = await client.get("/api/entitlements")
    assert resp.status_code == 200
    assert resp.json()["plan_name"] == "pro"
    assert resp.json()["max_members"] == 5


async def test_get_entitlements_requires_auth(client, workspace_id):
    resp = await client.get("/api/entitlements")
    assert resp.status_code == 401
