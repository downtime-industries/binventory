"""The REST API with a token from the agent access page."""

from datetime import datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from app.auth import workspace as workspace_auth
from app.core import config
from app.database import get_session
from app.main import app
from app.models import MCPCredentialScope, WorkspaceClaim
from app.schemas import ItemCreate
from app.services import entitlements, items, mcp_credentials
from app.services.keyless import RateLimiter


@pytest.fixture
async def client(session):
    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _key(session, workspace_id, scope=MCPCredentialScope.read_write):
    credential, token = await mcp_credentials.create_credential(session, workspace_id, "Till", scope)
    return credential, {"Authorization": f"Bearer {token}"}


async def test_a_token_manages_items_in_its_own_workspace(client, session, workspace_id, other_workspace_id):
    _, auth = await _key(session, workspace_id)
    made = await client.post("/api/items", headers=auth, json={"name": "Drill", "area": "Shop"})
    assert made.status_code == 200
    id = made.json()["id"]
    out = await client.post(f"/api/items/{id}/check-out", headers=auth, json={"borrower": "Sam"})
    assert out.json()["loans"][0]["borrower_name"] == "Sam"
    assert (await client.get("/api/loans?status=open", headers=auth)).json()["total"] == 1
    assert (await client.post(f"/api/items/{id}/check-in", headers=auth, json={})).status_code == 200

    theirs = await items.create_item(session, other_workspace_id, ItemCreate(name="Theirs"))
    assert (await client.get(f"/api/items/{theirs.id}", headers=auth)).status_code == 404
    elsewhere = {**auth, "X-Workspace-Id": str(other_workspace_id)}
    assert (await client.get("/api/items", headers=elsewhere)).status_code == 404


async def test_nobody_is_named_if_the_token_does_not_say(client, session, workspace_id):
    _, auth = await _key(session, workspace_id)
    item = await items.create_item(session, workspace_id, ItemCreate(name="Drill"))
    loan = (await client.post(f"/api/items/{item.id}/check-out", headers=auth)).json()["loans"][0]
    assert loan["borrower_name"] is None and loan["mine"] is False


async def test_read_only_means_read_only(client, session, workspace_id):
    _, auth = await _key(session, workspace_id, MCPCredentialScope.read_only)
    item = await items.create_item(session, workspace_id, ItemCreate(name="Drill"))
    assert (await client.get("/api/items", headers=auth)).status_code == 200
    for method, path in (
        ("POST", "/api/items"), ("PUT", f"/api/items/{item.id}"), ("DELETE", f"/api/items/{item.id}"),
        ("POST", f"/api/items/{item.id}/check-out"),
    ):
        reply = await client.request(method, path, headers=auth, json={"name": "x"})
        assert reply.status_code == 403, path


async def test_a_token_is_not_a_person_or_an_owner(client, session, workspace_id):
    """It can't make more tokens, invite anyone or read people's addresses."""
    _, auth = await _key(session, workspace_id)
    for method, path, body in (
        ("GET", "/api/me", None), ("GET", "/api/workspaces", None), ("GET", "/api/members", None),
        ("GET", "/api/connected-apps", None), ("POST", "/api/me/delete", {"username": "x"}),
    ):
        assert (await client.request(method, path, headers=auth, json=body)).status_code == 401, path
    for method, path, body in (
        ("GET", "/api/mcp-credentials", None), ("POST", "/api/mcp-credentials", {"name": "more"}),
        ("POST", "/api/invitations", {"email": "a@b.co", "role": "owner"}),
        ("POST", "/api/webhooks", {"url": "https://a.example", "events": ["item.created"]}),
        ("PUT", "/api/lending", {"loan_days": 3}), ("POST", "/api/join-link", None), ("GET", "/api/auth/billing-token", None),
    ):
        assert (await client.request(method, path, headers=auth, json=body)).status_code in (401, 403), path


async def test_revoking_or_losing_the_plan_ends_it_at_once(client, session, workspace_id):
    credential, auth = await _key(session, workspace_id)
    await entitlements.set_entitlements(session, workspace_id, "none", None, False, None)
    assert (await client.get("/api/items", headers=auth)).status_code == 402
    await entitlements.clear_entitlements(session, workspace_id)
    assert (await client.get("/api/items", headers=auth)).status_code == 200
    await mcp_credentials.revoke_credential(session, workspace_id, credential.id)
    assert (await client.get("/api/items", headers=auth)).status_code == 401


async def test_an_unclaimed_inventorys_key_stays_on_mcp(client, session, workspace_id):
    """Over MCP it has limits that the REST API doesn't apply, such as photos."""
    _, auth = await _key(session, workspace_id)
    now = datetime.utcnow()
    claim = WorkspaceClaim(workspace_id=workspace_id, nonce="n", created_at=now, expires_at=now + timedelta(days=7))
    session.add(claim)
    await session.commit()
    assert (await client.get("/api/items", headers=auth)).status_code == 403
    claim.claimed_at = now
    await session.commit()
    assert (await client.get("/api/items", headers=auth)).status_code == 200


async def test_requests_are_limited(client, session, workspace_id, monkeypatch):
    monkeypatch.setattr(config, "API_REQUESTS_PER_MINUTE", 2)
    monkeypatch.setattr(workspace_auth, "_key_requests", RateLimiter(60))
    _, auth = await _key(session, workspace_id)
    replies = [await client.get("/api/items", headers=auth) for _ in range(3)]
    assert [r.status_code for r in replies] == [200, 200, 429]
    assert int(replies[2].headers["Retry-After"]) > 0
