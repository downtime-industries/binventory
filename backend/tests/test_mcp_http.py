"""MCP over real HTTP requests: which identity a tool call runs as."""

from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

import app.main  # noqa: F401 - applies the /mcp path and host settings
from app import mcp_server
from app.models import MCPCredentialScope
from app.services import mcp_credentials

HEADERS = {"Accept": "application/json, text/event-stream", "Host": "localhost:3000"}


@pytest.fixture
def connect(engine, monkeypatch):
    """`async with connect() as client`. Not an async fixture, because the
    session manager has to be closed by the same task that opened it."""
    monkeypatch.setattr(mcp_server, "AsyncSessionLocal", async_sessionmaker(engine, expire_on_commit=False))
    monkeypatch.setattr("app.core.config.KEYLESS_ENABLED", True)
    # A session manager can only be run once, so each test gets its own.
    monkeypatch.setattr(mcp_server.mcp, "_session_manager", None)

    @asynccontextmanager
    async def _connect():
        http_app = mcp_server.MCPTokenAuthMiddleware(mcp_server.mcp.streamable_http_app())
        async with mcp_server.mcp.session_manager.run():
            async with AsyncClient(
                transport=ASGITransport(app=http_app), base_url="http://localhost:3000"
            ) as client:
                yield client

    return _connect


async def _call(client, tool, arguments=None, headers=None):
    return await client.post(
        mcp_server.mcp.settings.streamable_http_path,
        headers={**HEADERS, **(headers or {})},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments or {}}},
    )


async def test_revoked_caller_cannot_carry_on_without_the_header(connect, session, workspace_id):
    async with connect() as client:
        credential, token = await mcp_credentials.create_credential(
            session, workspace_id, "a", MCPCredentialScope.read_write
        )
        auth = {"Authorization": f"Bearer {token}"}
        first = await _call(client, "list_items", headers=auth)
        assert '"isError":false' in first.text
        assert "mcp-session-id" not in first.headers

        await mcp_credentials.revoke_credential(session, workspace_id, credential.id)
        assert (await _call(client, "list_items", headers=auth)).status_code == 401
        anonymous = await _call(client, "list_items")
        assert '"isError":true' in anonymous.text and "create_inventory" in anonymous.text


async def test_each_request_uses_its_own_token(connect, session, workspace_id, other_workspace_id):
    async with connect() as client:
        _, a = await mcp_credentials.create_credential(session, workspace_id, "a", MCPCredentialScope.read_write)
        _, b = await mcp_credentials.create_credential(session, other_workspace_id, "b", MCPCredentialScope.read_write)
        await _call(client, "create_item", {"name": "OnlyInA"}, {"Authorization": f"Bearer {a}"})
        assert "OnlyInA" in (await _call(client, "list_items", headers={"Authorization": f"Bearer {a}"})).text
        assert "OnlyInA" not in (await _call(client, "list_items", headers={"Authorization": f"Bearer {b}"})).text
