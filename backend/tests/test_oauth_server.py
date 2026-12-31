"""Signing an app in over OAuth, from discovery to a working /mcp request."""

import asyncio
import base64
import hashlib
import json
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, update

from app import mcp_server
from app.auth import oauth_clients
from app.auth.oauth import create_access_token
from app.database import get_session
from app.main import app
from app.models import ConnectedApp, ConnectedAppToken, Membership, MembershipRole, User
from app.routes.oauth_server import ISSUER, RESOURCE
from app.services import connected_apps, entitlements, workspaces
from tests.test_mcp_http import _call, connect  # noqa: F401 - a fixture

CLAUDE = "https://claude.example/oauth/client.json"
CALLBACK = "https://claude.example/callback"
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")


@pytest.fixture(autouse=True)
def published(monkeypatch):
    """The documents apps publish, by address."""
    documents = {CLAUDE: {"client_id": CLAUDE, "client_name": "Claude", "redirect_uris": [CALLBACK]}}

    async def fetch(url):
        if url not in documents:
            raise oauth_clients.ClientError("the app's description couldn't be read")
        return json.dumps(documents[url]).encode()

    monkeypatch.setattr(oauth_clients, "_fetch", fetch)
    monkeypatch.setattr(oauth_clients, "_fetches", oauth_clients.RateLimiter(60))
    oauth_clients._cache.clear()
    return documents


@pytest.fixture
async def client(session):
    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
async def ana(session, workspace_id):
    user = await workspaces.get_or_create_user(session, "ana@example.com")
    session.add(Membership(user_id=user.id, workspace_id=workspace_id, role=MembershipRole.owner))
    await session.commit()
    return user


def _auth(username="ana@example.com"):
    return {"Authorization": f"Bearer {create_access_token({'sub': username})}"}


def _query(url):
    return {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}


async def _authorize(client, **changes):
    params = {
        "response_type": "code",
        "client_id": CLAUDE,
        "redirect_uri": CALLBACK,
        "state": "s&1",
        "code_challenge": CHALLENGE,
        "code_challenge_method": "S256",
        "resource": RESOURCE,
        "scope": "inventory:read inventory:write",
        **changes,
    }
    response = await client.get("/oauth/authorize", params={k: v for k, v in params.items() if v is not None})
    assert response.status_code == 302
    return response.headers["location"]


async def _approve(client, workspace_id, username="ana@example.com", read_only=False, **changes):
    request = _query(await _authorize(client, **changes))["request"]
    return await client.post(
        "/api/connect",
        json={"request": request, "workspace_id": workspace_id, "read_only": read_only},
        headers=_auth(username),
    )


async def _code(client, workspace_id, **kwargs):
    response = await _approve(client, workspace_id, **kwargs)
    assert response.status_code == 200, response.text
    return _query(response.json()["redirect_to"])["code"]


async def _exchange(client, code, **changes):
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": CLAUDE,
        "redirect_uri": CALLBACK,
        "code_verifier": VERIFIER,
        "resource": RESOURCE,
        **changes,
    }
    return await client.post("/oauth/token", data={k: v for k, v in form.items() if v is not None})


async def _refresh(client, token, client_id=CLAUDE):
    return await client.post(
        "/oauth/token", data={"grant_type": "refresh_token", "refresh_token": token, "client_id": client_id}
    )


async def _tokens(client, workspace_id, **kwargs):
    response = await _exchange(client, await _code(client, workspace_id, **kwargs))
    assert response.status_code == 200, response.text
    return response.json()


# --- Discovery ---


async def test_discovery_documents_agree(client):
    for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
        resource = (await client.get(path)).json()
        assert resource["resource"] == RESOURCE and resource["authorization_servers"] == [ISSUER]
    server = (await client.get("/.well-known/oauth-authorization-server")).json()
    assert server["issuer"] == ISSUER
    assert server["code_challenge_methods_supported"] == ["S256"]
    # Claude only uses its published document when it sees both of these.
    assert server["client_id_metadata_document_supported"] is True
    assert "none" in server["token_endpoint_auth_methods_supported"]


# --- The whole way through ---


async def test_connect_use_refresh_disconnect(client, connect, session, ana, workspace_id):  # noqa: F811
    reply = await _approve(client, workspace_id)
    url = reply.json()["redirect_to"]
    assert url.startswith(f"{CALLBACK}?")
    answer = _query(url)
    assert answer["state"] == "s&1" and answer["iss"] == ISSUER

    issued = await _exchange(client, answer["code"])
    assert issued.headers["cache-control"] == "no-store"
    tokens = issued.json()
    assert tokens["token_type"] == "Bearer" and tokens["scope"] == "inventory:read inventory:write"

    async with connect() as mcp:
        bearer = {"Authorization": f"Bearer {tokens['access_token']}"}
        added = await _call(mcp, "add_item", {"name": "Tent"}, bearer)
        assert '"isError":false' in added.text
        assert '"isError":false' in (await _call(mcp, "sign_in", headers=bearer)).text

        # Requests already under way with the old access token still work.
        fresh = (await _refresh(client, tokens["refresh_token"])).json()
        assert fresh["refresh_token"] != tokens["refresh_token"]
        for token in (tokens, fresh):
            headers = {"Authorization": f"Bearer {token['access_token']}"}
            assert "Tent" in (await _call(mcp, "list_items", headers=headers)).text

        listed = (await client.get("/api/connected-apps", headers=_auth())).json()
        assert [(a["name"], a["can_write"], a["connected_by"]) for a in listed] == [
            ("Claude (claude.example)", True, "ana@example.com")
        ]
        assert listed[0]["last_used_at"]
        assert (await client.delete(f"/api/connected-apps/{listed[0]['id']}", headers=_auth())).status_code == 200

        refused = await _call(mcp, "list_items", headers={"Authorization": f"Bearer {fresh['access_token']}"})
        assert refused.status_code == 401
        assert 'error="invalid_token"' in refused.headers["www-authenticate"]
        assert (await _refresh(client, fresh["refresh_token"])).json()["error"] == "invalid_grant"
    assert await session.scalar(select(func.count()).select_from(ConnectedAppToken)) == 0


async def test_read_only_when_the_person_or_the_app_says_so(client, connect, ana, workspace_id):  # noqa: F811
    async with connect() as mcp:
        for kwargs in ({"read_only": True}, {"scope": "inventory:read"}):
            tokens = await _tokens(client, workspace_id, **kwargs)
            assert tokens["scope"] == "inventory:read"
            bearer = {"Authorization": f"Bearer {tokens['access_token']}"}
            assert "read-only" in (await _call(mcp, "add_item", {"name": "Tent"}, bearer)).text
            assert '"isError":false' in (await _call(mcp, "list_items", headers=bearer)).text


async def test_unknown_scopes_are_left_out(client, ana, workspace_id):
    assert (await _tokens(client, workspace_id, scope="openid inventory:read"))["scope"] == "inventory:read"
    assert "write" in (await _tokens(client, workspace_id, scope=None))["scope"]


# --- Asking ---


@pytest.mark.parametrize(
    "changes",
    [
        {"redirect_uri": "https://evil.example/callback"},
        {"redirect_uri": f"{CALLBACK}/more"},
        {"redirect_uri": None},
        {"client_id": "https://unknown.example/client.json"},
        {"client_id": "app.e30.forged"},
        {"client_id": "app.é.é"},
        {"client_id": None},
    ],
)
async def test_an_unproven_address_is_never_redirected_to(client, changes):
    location = await _authorize(client, **changes)
    assert location.startswith("/connect?problem=")


@pytest.mark.parametrize(
    "changes, error",
    [
        ({"response_type": "token"}, "unsupported_response_type"),
        ({"code_challenge": None}, "invalid_request"),
        ({"code_challenge_method": "plain"}, "invalid_request"),
        ({"code_challenge_method": None}, "invalid_request"),
        ({"resource": "https://other.example/mcp"}, "invalid_target"),
        ({"state": "x" * 3000}, "invalid_request"),
    ],
)
async def test_other_mistakes_are_reported_to_the_app(client, changes, error):
    location = await _authorize(client, **changes)
    assert location.startswith(CALLBACK)
    assert _query(location)["error"] == error and _query(location)["iss"] == ISSUER


async def test_the_person_is_told_who_is_asking(client):
    request = _query(await _authorize(client))["request"]
    shown = (await client.get("/api/connect", params={"request": request})).json()
    assert (shown["host"], shown["name"], shown["returns_to"]) == ("claude.example", "Claude", "claude.example")
    assert shown["is_local"] is False and shown["wants_write"] is True
    assert _query(shown["cancel_url"])["error"] == "access_denied"


async def test_a_session_token_and_a_request_are_not_interchangeable(client, ana, workspace_id):
    session_token = create_access_token({"sub": "ana@example.com"})
    assert (await client.get("/api/connect", params={"request": session_token})).status_code == 404
    request = _query(await _authorize(client))["request"]
    assert (await client.get("/api/me", headers={"Authorization": f"Bearer {request}"})).status_code == 401


async def test_only_a_signed_in_member_can_approve(client, session, ana, workspace_id, other_workspace_id):
    request = _query(await _authorize(client))["request"]
    body = {"request": request, "workspace_id": workspace_id}
    assert (await client.post("/api/connect", json=body)).status_code == 401
    assert (await _approve(client, other_workspace_id)).status_code == 404
    assert (await _approve(client, workspace_id, username="stranger@example.com")).status_code == 401
    session.add(User(username="stranger@example.com"))
    await session.commit()
    assert (await _approve(client, workspace_id, username="stranger@example.com")).status_code == 404
    assert await session.scalar(select(func.count()).select_from(ConnectedApp)) == 0


async def test_plan_without_agent_access(client, session, ana, workspace_id):
    await entitlements.set_entitlements(session, workspace_id, plan_name="x", max_members=1, mcp_enabled=False, storage_quota_bytes=1)
    assert (await _approve(client, workspace_id)).status_code == 402


# --- Codes and tokens ---


@pytest.mark.parametrize(
    "changes, error",
    [
        ({"code_verifier": "w" * 64}, "invalid_grant"),
        ({"code_verifier": None}, "invalid_grant"),
        ({"client_id": "https://evil.example/client.json"}, "invalid_grant"),
        ({"redirect_uri": "https://evil.example/callback"}, "invalid_grant"),
        ({"code": "bvac_nope"}, "invalid_grant"),
        ({"client_id": None}, "invalid_request"),
        ({"resource": "https://other.example/mcp"}, "invalid_target"),
        ({"grant_type": "password"}, "unsupported_grant_type"),
    ],
)
async def test_a_stolen_code_is_useless_and_stays_valid_for_its_app(client, ana, workspace_id, changes, error):
    code = await _code(client, workspace_id)
    refused = await _exchange(client, **{"code": code, **changes})
    assert refused.status_code == 400 and refused.json()["error"] == error
    assert (await _exchange(client, code)).status_code == 200


async def test_a_code_works_once_and_reuse_ends_the_connection(client, ana, workspace_id):
    code = await _code(client, workspace_id)
    tokens = (await _exchange(client, code)).json()
    assert (await _exchange(client, code)).json()["error"] == "invalid_grant"
    assert (await _refresh(client, tokens["refresh_token"])).json()["error"] == "invalid_grant"


async def test_codes_and_access_tokens_expire(client, session, ana, workspace_id):
    past = datetime.utcnow() - timedelta(seconds=1)
    code = await _code(client, workspace_id)
    await session.execute(update(ConnectedAppToken).values(expires_at=past))
    await session.commit()
    assert (await _exchange(client, code)).json()["error"] == "invalid_grant"

    tokens = await _tokens(client, workspace_id)
    assert await session.scalar(select(func.count()).select_from(ConnectedApp)) == 1, "the abandoned one is gone"
    await session.execute(
        update(ConnectedAppToken).where(ConnectedAppToken.kind == "access").values(expires_at=past)
    )
    await session.commit()
    assert await connected_apps.get_by_access_token(session, tokens["access_token"]) is None
    assert (await _refresh(client, tokens["refresh_token"])).status_code == 200


async def test_refresh_token_retry_is_fine_but_later_reuse_is_not(client, session, ana, workspace_id):
    tokens = await _tokens(client, workspace_id)
    assert (await _refresh(client, tokens["refresh_token"], "https://evil.example/c")).status_code == 400
    first = (await _refresh(client, tokens["refresh_token"])).json()
    assert (await _refresh(client, tokens["refresh_token"])).status_code == 200

    old = datetime.utcnow() - timedelta(minutes=5)
    await session.execute(
        update(ConnectedAppToken).where(ConnectedAppToken.used_at.is_not(None)).values(used_at=old)
    )
    await session.commit()
    assert (await _refresh(client, tokens["refresh_token"])).json()["error"] == "invalid_grant"
    assert (await _refresh(client, first["refresh_token"])).json()["error"] == "invalid_grant"


async def test_token_kinds_cannot_stand_in_for_each_other(client, session, ana, workspace_id):
    tokens = await _tokens(client, workspace_id)
    assert await connected_apps.get_by_access_token(session, tokens["refresh_token"]) is None
    assert (await _refresh(client, tokens["access_token"])).status_code == 400


async def test_simultaneous_exchanges_give_one_connection(engine, session, ana, workspace_id):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    code = await connected_apps.approve(
        session, user_id=ana.id, workspace_id=workspace_id, client_id="c", name="c", can_write=True,
        redirect_uri=CALLBACK, code_challenge=CHALLENGE,
    )  # fmt: skip
    make = async_sessionmaker(engine, expire_on_commit=False)

    async def exchange():
        async with make() as own:
            return await connected_apps.exchange_code(own, code, "c", CALLBACK, VERIFIER)

    results = await asyncio.gather(*(exchange() for _ in range(5)), return_exceptions=True)
    assert sum(isinstance(r, connected_apps.IssuedTokens) for r in results) <= 1


async def test_leaving_the_workspace_ends_access(client, session, ana, workspace_id):
    ben = await workspaces.get_or_create_user(session, "ben@example.com")
    session.add(Membership(user_id=ben.id, workspace_id=workspace_id, role=MembershipRole.member))
    await session.commit()
    tokens = await _tokens(client, workspace_id, username="ben@example.com")
    assert await connected_apps.get_by_access_token(session, tokens["access_token"])
    await workspaces.remove_member(session, workspace_id, ben.id)
    assert await connected_apps.get_by_access_token(session, tokens["access_token"]) is None
    assert (await _refresh(client, tokens["refresh_token"])).status_code == 400


async def test_an_app_can_disconnect_itself(client, session, ana, workspace_id):
    tokens = await _tokens(client, workspace_id)
    form = {"token": tokens["refresh_token"], "client_id": "https://evil.example/c"}
    assert (await client.post("/oauth/revoke", data=form)).status_code == 200
    assert await connected_apps.get_by_access_token(session, tokens["access_token"])
    assert (await client.post("/oauth/revoke", data={**form, "client_id": CLAUDE})).status_code == 200
    assert await connected_apps.get_by_access_token(session, tokens["access_token"]) is None


async def test_members_manage_their_own_and_owners_manage_all(client, session, ana, workspace_id, other_workspace_id):
    ben = await workspaces.get_or_create_user(session, "ben@example.com")
    eve = await workspaces.get_or_create_user(session, "eve@example.com")
    session.add(Membership(user_id=ben.id, workspace_id=workspace_id, role=MembershipRole.member))
    session.add(Membership(user_id=eve.id, workspace_id=other_workspace_id, role=MembershipRole.owner))
    await session.commit()
    await _tokens(client, workspace_id)
    await _tokens(client, workspace_id, username="ben@example.com")

    async def listed(username):
        response = await client.get("/api/connected-apps", headers=_auth(username))
        return {a["connected_by"]: a["id"] for a in response.json()}

    everyone = await listed("ana@example.com")
    assert set(everyone) == {"ana@example.com", "ben@example.com"}
    assert set(await listed("ben@example.com")) == {"ben@example.com"}
    assert await listed("eve@example.com") == {}
    for username in ("ben@example.com", "eve@example.com"):
        url = f"/api/connected-apps/{everyone['ana@example.com']}"
        assert (await client.delete(url, headers=_auth(username))).status_code == 404
    url = f"/api/connected-apps/{everyone['ben@example.com']}"
    assert (await client.delete(url, headers=_auth())).status_code == 200


# --- Signing in from a connection that has no token ---


async def test_sign_in_is_the_only_tool_that_asks_for_it(connect):  # noqa: F811
    async with connect() as mcp:
        refused = await _call(mcp, "sign_in")
        assert refused.status_code == 401
        challenge = refused.headers["www-authenticate"]
        assert f'resource_metadata="{ISSUER}/.well-known/oauth-protected-resource/mcp"' in challenge
        assert refused.json()["result"]["_meta"]["mcp/www_authenticate"] == [challenge]
        for tool in ("list_items", "find_item"):
            response = await _call(mcp, tool, {"query": "x"} if tool == "find_item" else {})
            assert response.status_code == 200 and "sign_in" in response.text


async def test_sign_in_is_found_inside_a_batch_and_junk_is_passed_on(monkeypatch):
    monkeypatch.setattr("app.core.config.KEYLESS_ENABLED", True)
    seen = []

    async def inner(scope, receive, send):
        seen.append((await receive())["body"])
        await mcp_server.JSONResponse({})(scope, receive, send)

    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "sign_in"}}
    transport = ASGITransport(app=mcp_server.MCPTokenAuthMiddleware(inner))
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        assert (await http.post("/", json=[{"method": "ping"}, call])).status_code == 401
        for junk in (b"not json", b"[1, null]", b'{"method":"tools/call","params":[]}', b"\xff"):
            assert (await http.post("/", content=junk)).status_code == 200
    assert seen == [b"not json", b"[1, null]", b'{"method":"tools/call","params":[]}', b"\xff"]


async def test_without_keyless_every_request_asks_to_sign_in(connect, monkeypatch):  # noqa: F811
    async with connect() as mcp:
        monkeypatch.setattr("app.core.config.KEYLESS_ENABLED", False)
        refused = await _call(mcp, "list_items")
        assert refused.status_code == 401 and "resource_metadata" in refused.headers["www-authenticate"]


async def test_every_tool_says_whether_it_needs_signing_in():
    schemes = {
        tool.name: [s["type"] for s in tool.meta["securitySchemes"]] for tool in await mcp_server.mcp.list_tools()
    }
    assert schemes.pop("sign_in") == ["oauth2"]
    assert schemes.pop("create_inventory") == ["noauth"]
    assert schemes and all(value == ["noauth", "oauth2"] for value in schemes.values())
