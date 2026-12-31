"""create_inventory over real HTTP requests."""

import json

import pytest

from app import mcp_keyless, mcp_server
from app.core import config
from app.models import MCPCredentialScope
from app.services import keyless, mcp_credentials

from .test_mcp_http import HEADERS, _call, connect  # noqa: F401


@pytest.fixture(autouse=True)
def _fresh_limits(monkeypatch):
    monkeypatch.setattr(keyless, "_creations", keyless.RateLimiter(3600))
    monkeypatch.setattr(keyless, "_requests", keyless.RateLimiter(60))


def _result(response):
    data = next(line[6:] for line in response.text.splitlines() if line.startswith("data: "))
    result = json.loads(data)["result"]
    text = result["content"][0]["text"]
    return text if result["isError"] else json.loads(text)


async def test_start_use_and_hand_over(connect, session):  # noqa: F811
    async with connect() as client:
        agent = {"User-Agent": "claude-code/2.0 (cli)"}
        started = _result(await _call(client, "create_inventory", {"name": "Garage"}, agent))
        assert started["claim_url"] in started["message"]
        assert started["inventory_key"] not in started["message"] + started["claim_url"]
        assert started["limits"]["items"] == 200
        assert started["expires_at"].endswith("Z")

        async with mcp_server.AsyncSessionLocal() as s:
            credential = await mcp_credentials.get_credential_by_token(s, started["inventory_key"])
        assert credential.name == "Started by claude-code"

        # The same key also works as an ordinary token, and then there is
        # nothing left to create.
        auth = {"Authorization": f"Bearer {started['inventory_key']}"}
        assert _result(await _call(client, "list_items", headers=auth))["total"] == 0
        assert "already has an inventory" in _result(await _call(client, "create_inventory", headers=auth))


async def test_key_opens_the_inventory_until_the_request_limit(connect, session, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "KEYLESS_REQUESTS_PER_MINUTE", 3)
    async with connect() as client:
        key = _result(await _call(client, "create_inventory", {"client_name": "Test"}))["inventory_key"]
    token = mcp_server._mcp_anonymous.set(True)
    try:
        for _ in range(2):
            async with mcp_server.open_inventory(key, write=True) as inventory:
                assert "/claim/" in inventory.message
        with pytest.raises(ValueError, match="Too many requests"):
            async with mcp_server.open_inventory(key):
                pass
    finally:
        mcp_server._mcp_anonymous.reset(token)


async def test_creations_are_limited_by_forwarded_address(connect, session, monkeypatch):  # noqa: F811
    monkeypatch.setattr(config, "KEYLESS_CREATIONS_PER_IP_PER_HOUR", 1)
    async with connect() as client:
        a, b = {"CF-Connecting-IP": "192.0.2.1"}, {"CF-Connecting-IP": "192.0.2.2"}
        assert "inventory_key" in _result(await _call(client, "create_inventory", headers=a))
        assert "started recently" in _result(await _call(client, "create_inventory", headers=a))
        assert "inventory_key" in _result(await _call(client, "create_inventory", headers=b))


async def test_not_for_token_or_stdio_connections(connect, session, workspace_id):  # noqa: F811
    _, token = await mcp_credentials.create_credential(session, workspace_id, "k", MCPCredentialScope.read_write)
    async with connect() as client:
        response = await _call(client, "create_inventory", headers={"Authorization": f"Bearer {token}"})
        assert "already has an inventory" in _result(response)
    with pytest.raises(Exception, match="already has an inventory"):
        await mcp_server.mcp.call_tool("create_inventory", {})


async def test_annotations():
    tool = next(t for t in await mcp_server.mcp.list_tools() if t.name == "create_inventory")
    hints = tool.annotations
    assert (hints.readOnlyHint, hints.destructiveHint, hints.idempotentHint) == (False, False, False)


@pytest.mark.parametrize(
    "header, peer, expected",
    [
        ("192.0.2.9", "10.0.0.1", "192.0.2.9"),
        (None, "10.0.0.1", "10.0.0.1"),
        ("not an address", "10.0.0.1", "10.0.0.1"),
        ("2001:db8:1:2:3::4", "10.0.0.1", "2001:db8:1:2::/64"),
        ("::ffff:192.0.2.9", "10.0.0.1", "192.0.2.9"),
        (None, None, "unknown"),
    ],
)
def test_caller_ip(header, peer, expected):
    headers = [(b"cf-connecting-ip", header.encode())] if header else []
    scope = {"type": "http", "headers": headers, "client": (peer, 1) if peer else None}
    assert mcp_keyless._caller_ip(scope) == expected
