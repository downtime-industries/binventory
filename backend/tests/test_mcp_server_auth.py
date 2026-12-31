"""Unit-level coverage for mcp_server.py's Phase 5 auth wiring, to
complement the live end-to-end verification (a real MCP client over
streamable-http, done manually against a running server) with fast,
repeatable checks of: the middleware's 401 paths, that the auth contextvar
it sets is actually visible to whatever runs downstream in the same
request, workspace resolution priority, and read-only scope enforcement.
"""

import json
from datetime import datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import mcp_server
from app.models import MCPCredentialScope, WorkspaceClaim
from app.services import entitlements as entitlements_service
from app.services import mcp_credentials
from app.services import workspaces as workspaces_service


@pytest.fixture(autouse=True)
def _bind_mcp_server_to_test_session(engine, monkeypatch):
    """mcp_server.py opens its own sessions via a module-level
    AsyncSessionLocal rather than FastAPI's get_session dependency (it has
    no request-scoped DI) - point that at the same engine the `session`
    fixture uses so committed test data is visible to it."""
    test_session_local = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(mcp_server, "AsyncSessionLocal", test_session_local)


async def _echo_auth_ctx_app(scope, receive, send):
    """A minimal downstream ASGI app that reports whatever auth context the
    middleware set - proving it's visible in the same request, not just
    that the middleware ran."""
    ctx = mcp_server._mcp_auth_ctx.get()
    body = json.dumps(
        {"workspace_id": ctx.workspace_id, "scope": ctx.scope.value} if ctx else None
    ).encode()
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
    await send({"type": "http.response.body", "body": body})


@pytest.fixture
async def client():
    app = mcp_server.MCPTokenAuthMiddleware(_echo_auth_ctx_app)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def test_missing_bearer_token_401s(client):
    resp = await client.get("/mcp")
    assert resp.status_code == 401


async def test_non_bearer_auth_header_401s(client):
    resp = await client.get("/mcp", headers={"Authorization": "Basic dXNlcjpwYXNz"})
    assert resp.status_code == 401


async def test_invalid_token_401s(client):
    resp = await client.get("/mcp", headers={"Authorization": "Bearer bvmcp_not-a-real-token"})
    assert resp.status_code == 401


async def test_valid_token_sets_auth_context_visible_downstream(client, session, workspace_id):
    _, token = await mcp_credentials.create_credential(
        session, workspace_id, "agent", MCPCredentialScope.read_write
    )
    resp = await client.get("/mcp", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == {"workspace_id": workspace_id, "scope": "read_write"}


async def test_revoked_token_401s(client, session, workspace_id):
    credential, token = await mcp_credentials.create_credential(
        session, workspace_id, "agent", MCPCredentialScope.read_write
    )
    await mcp_credentials.revoke_credential(session, workspace_id, credential.id)

    resp = await client.get("/mcp", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


async def test_two_credentials_resolve_to_their_own_workspace(client, session, workspace_id, other_workspace_id):
    _, token_a = await mcp_credentials.create_credential(
        session, workspace_id, "a", MCPCredentialScope.read_write
    )
    _, token_b = await mcp_credentials.create_credential(
        session, other_workspace_id, "b", MCPCredentialScope.read_only
    )

    resp_a = await client.get("/mcp", headers={"Authorization": f"Bearer {token_a}"})
    resp_b = await client.get("/mcp", headers={"Authorization": f"Bearer {token_b}"})
    assert resp_a.json()["workspace_id"] == workspace_id
    assert resp_b.json()["workspace_id"] == other_workspace_id


# --- Entitlement enforcement (Phase 8) ---


async def test_mcp_disabled_workspace_402s_even_with_valid_credential(client, session, workspace_id):
    _, token = await mcp_credentials.create_credential(
        session, workspace_id, "agent", MCPCredentialScope.read_write
    )
    await entitlements_service.set_entitlements(
        session, workspace_id, plan_name="free", max_members=None, mcp_enabled=False, storage_quota_bytes=None
    )

    resp = await client.get("/mcp", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 402
    # The downstream app never ran - no echoed auth context in the body.
    assert "workspace_id" not in resp.text


async def test_mcp_enabled_workspace_still_authenticates(client, session, workspace_id):
    _, token = await mcp_credentials.create_credential(
        session, workspace_id, "agent", MCPCredentialScope.read_write
    )
    await entitlements_service.set_entitlements(
        session, workspace_id, plan_name="team", max_members=None, mcp_enabled=True, storage_quota_bytes=None
    )

    resp = await client.get("/mcp", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == {"workspace_id": workspace_id, "scope": "read_write"}


async def test_two_credentials_different_mcp_entitlements_status(
    client, session, workspace_id, other_workspace_id
):
    _, token_a = await mcp_credentials.create_credential(session, workspace_id, "a", MCPCredentialScope.read_write)
    _, token_b = await mcp_credentials.create_credential(
        session, other_workspace_id, "b", MCPCredentialScope.read_only
    )
    await entitlements_service.set_entitlements(
        session, workspace_id, plan_name="free", max_members=None, mcp_enabled=False, storage_quota_bytes=None
    )

    resp_a = await client.get("/mcp", headers={"Authorization": f"Bearer {token_a}"})
    resp_b = await client.get("/mcp", headers={"Authorization": f"Bearer {token_b}"})
    assert resp_a.status_code == 402
    assert resp_b.status_code == 200


async def test_resolve_workspace_id_prefers_auth_context_over_env(session, workspace_id, monkeypatch):
    monkeypatch.setenv("MCP_WORKSPACE_ID", str(workspace_id + 999))
    ctx_token = mcp_server._mcp_auth_ctx.set(
        mcp_server._MCPAuthContext(workspace_id=workspace_id, scope=MCPCredentialScope.read_write)
    )
    try:
        resolved = await mcp_server._resolve_workspace_id(session)
        assert resolved == workspace_id
    finally:
        mcp_server._mcp_auth_ctx.reset(ctx_token)


async def test_resolve_workspace_id_falls_back_to_env_var_when_no_auth_context(session, workspace_id, monkeypatch):
    monkeypatch.setenv("MCP_WORKSPACE_ID", str(workspace_id))
    resolved = await mcp_server._resolve_workspace_id(session)
    assert resolved == workspace_id


async def test_resolve_workspace_id_auto_detects_sole_workspace(session, workspace_id, monkeypatch):
    monkeypatch.delenv("MCP_WORKSPACE_ID", raising=False)
    resolved = await mcp_server._resolve_workspace_id(session)
    assert resolved == workspace_id


async def test_resolve_workspace_id_raises_when_ambiguous(session, workspace_id, other_workspace_id, monkeypatch):
    monkeypatch.delenv("MCP_WORKSPACE_ID", raising=False)
    with pytest.raises(ValueError, match="Multiple workspaces"):
        await mcp_server._resolve_workspace_id(session)


def test_require_write_access_allows_read_write():
    ctx_token = mcp_server._mcp_auth_ctx.set(
        mcp_server._MCPAuthContext(workspace_id=1, scope=MCPCredentialScope.read_write)
    )
    try:
        mcp_server._require_write_access()  # must not raise
    finally:
        mcp_server._mcp_auth_ctx.reset(ctx_token)


def test_require_write_access_blocks_read_only():
    ctx_token = mcp_server._mcp_auth_ctx.set(
        mcp_server._MCPAuthContext(workspace_id=1, scope=MCPCredentialScope.read_only)
    )
    try:
        with pytest.raises(ValueError, match="read-only"):
            mcp_server._require_write_access()
    finally:
        mcp_server._mcp_auth_ctx.reset(ctx_token)


def test_require_write_access_allows_stdio_with_no_auth_context():
    """No auth context at all means stdio transport (trusted local
    subprocess) - full access, matching pre-Phase-5 behavior."""
    assert mcp_server._mcp_auth_ctx.get() is None
    mcp_server._require_write_access()  # must not raise


# --- Connections without a token (keyless) ---


@pytest.fixture
def anonymous():
    token = mcp_server._mcp_anonymous.set(True)
    yield
    mcp_server._mcp_anonymous.reset(token)


async def _add_claim(session, workspace_id, expires_in=timedelta(days=7), claimed=False):
    now = datetime.utcnow()
    session.add(
        WorkspaceClaim(
            workspace_id=workspace_id,
            nonce="n",
            created_at=now,
            expires_at=now + expires_in,
            claimed_at=now if claimed else None,
        )
    )
    await session.commit()


async def _key(session, workspace_id, scope=MCPCredentialScope.read_write):
    return (await mcp_credentials.create_credential(session, workspace_id, "k", scope))[1]


async def test_keyless_connection_is_let_through_but_marked_anonymous(session, workspace_id, monkeypatch):
    monkeypatch.setattr("app.core.config.KEYLESS_ENABLED", True)
    seen = []

    async def inner(scope, receive, send):
        seen.append(mcp_server._mcp_anonymous.get())
        await _echo_auth_ctx_app(scope, receive, send)

    transport = ASGITransport(app=mcp_server.MCPTokenAuthMiddleware(inner))
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        assert (await ac.get("/mcp")).json() is None
        assert (await ac.get("/mcp", headers={"Authorization": "Bearer nope"})).status_code == 401
    assert seen == [True]


async def test_anonymous_never_falls_back_to_the_sole_workspace(session, workspace_id, anonymous, monkeypatch):
    monkeypatch.setenv("MCP_WORKSPACE_ID", str(workspace_id))
    with pytest.raises(ValueError, match="create_inventory"):
        async with mcp_server.open_inventory():
            pass
    with pytest.raises(ValueError, match="create_inventory"):
        await mcp_server._resolve_workspace_id(session)


async def test_inventory_key_opens_its_own_workspace(session, workspace_id, other_workspace_id, anonymous):
    key = await _key(session, other_workspace_id)
    await _add_claim(session, other_workspace_id)
    async with mcp_server.open_inventory(key, write=True) as inv:
        assert inv.workspace_id == other_workspace_id
        assert "/claim/" in inv.reply({"a": 1})["message"]


async def test_claimed_inventory_has_no_message(session, workspace_id, anonymous):
    await _add_claim(session, workspace_id, expires_in=timedelta(days=-1), claimed=True)
    async with mcp_server.open_inventory(await _key(session, workspace_id)) as inv:
        assert inv.reply({"a": 1}) == {"a": 1}


async def test_expired_inventory_is_refused_as_key_and_as_bearer(client, session, workspace_id, anonymous):
    key = await _key(session, workspace_id)
    await _add_claim(session, workspace_id, expires_in=timedelta(seconds=-1))
    with pytest.raises(ValueError, match="expired"):
        async with mcp_server.open_inventory(key):
            pass
    assert (await client.get("/mcp", headers={"Authorization": f"Bearer {key}"})).status_code == 401


async def test_read_only_key_cannot_write(session, workspace_id, anonymous):
    key = await _key(session, workspace_id, MCPCredentialScope.read_only)
    with pytest.raises(ValueError, match="read-only"):
        async with mcp_server.open_inventory(key, write=True):
            pass


async def test_bearer_token_wins_over_inventory_key(session, workspace_id, other_workspace_id):
    key = await _key(session, other_workspace_id)
    token = mcp_server._mcp_auth_ctx.set(
        mcp_server._MCPAuthContext(workspace_id=workspace_id, scope=MCPCredentialScope.read_only)
    )
    try:
        async with mcp_server.open_inventory(key) as inv:
            assert inv.workspace_id == workspace_id
        with pytest.raises(ValueError, match="read-only"):
            async with mcp_server.open_inventory(key, write=True):
                pass
    finally:
        mcp_server._mcp_auth_ctx.reset(token)


async def test_new_user_does_not_inherit_a_sole_keyless_workspace(session, workspace_id):
    await _add_claim(session, workspace_id)
    user = await workspaces_service.get_or_create_user(session, "someone")
    await workspaces_service.ensure_bootstrap_membership(session, user)
    assert await workspaces_service.list_memberships(session, user.id) == []


async def test_first_user_still_gets_the_default_workspace_beside_a_keyless_one(
    session, workspace_id, other_workspace_id
):
    await _add_claim(session, other_workspace_id)
    user = await workspaces_service.register_user(session, "first@example.com", "long-enough-1")
    memberships = await workspaces_service.list_memberships(session, user.id)
    assert [m.workspace_id for m in memberships] == [workspace_id]


@pytest.mark.parametrize("chunked", [False, True])
async def test_oversized_bodies_are_refused_before_reaching_the_server(monkeypatch, chunked):
    monkeypatch.setattr(mcp_server, "MAX_BODY_BYTES", 10)
    received = []

    async def inner(scope, receive, send):
        received.append((await receive())["body"])
        await _echo_auth_ctx_app(scope, receive, send)

    async def chunks(data):
        for i in range(0, len(data), 4):
            yield data[i : i + 4]

    transport = ASGITransport(app=mcp_server.BodyLimitMiddleware(inner))
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        for data, status in ((b"x" * 11, 413), (b"x" * 10, 200)):
            resp = await ac.post("/mcp", content=chunks(data) if chunked else data)
            assert resp.status_code == status
    assert len(received) == 1
