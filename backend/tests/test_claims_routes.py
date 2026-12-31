import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.auth.oauth import create_access_token
from app.core import config
from app.database import get_session
from app.main import app
from app.models import Membership, User
from app.schemas import ItemCreate
from app.services import items, keyless


@pytest.fixture
async def client(session, monkeypatch):
    async def override_get_session():
        yield session

    monkeypatch.setattr(config, "KEYLESS_ENABLED", True)
    monkeypatch.setattr(keyless, "_creations", keyless.RateLimiter(3600))
    app.dependency_overrides[get_session] = override_get_session
    session.add_all([User(username="a"), User(username="b")])
    await session.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
async def started(client, session):
    started = await keyless.create_inventory(session, "Garage", "Claude", "192.0.2.1")
    for n in range(7):
        await items.create_item(session, started.claim.workspace_id, ItemCreate(name=f"Thing {n}"))
    return started


def _auth(username):
    return {"Authorization": f"Bearer {create_access_token({'sub': username})}"}


def _url(started):
    return f"/api/claims/{keyless.claim_token(started.claim)}"


async def test_preview_is_public_and_never_claims(client, session, started):
    for headers in ({}, _auth("a")):
        response = await client.get(_url(started), headers=headers)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        body = response.json()
        assert (body["status"], body["inventory_name"], body["item_count"]) == ("valid", "Garage", 7)
        assert body["item_names"] == ["Thing 6", "Thing 5", "Thing 4", "Thing 3", "Thing 2"]
    assert await session.scalar(select(func.count()).select_from(Membership)) == 0
    assert (await keyless.get_claim(session, started.claim.workspace_id)).claimed_at is None


@pytest.mark.parametrize("token", ["nope", "1." + "0" * 64, "99999999999999999999." + "0" * 64, "%00", "1.é"])
async def test_bad_tokens_are_not_found(client, started, token):
    assert (await client.get(f"/api/claims/{token}")).status_code == 404
    assert (await client.post(f"/api/claims/{token}", headers=_auth("a"))).status_code == 404


async def test_claiming(client, session, started):
    ws = started.claim.workspace_id
    assert (await client.post(_url(started))).status_code == 401

    first = await client.post(_url(started), headers=_auth("a"))
    assert (first.status_code, first.json()) == (200, {"workspace_id": ws})
    assert (await client.post(_url(started), headers=_auth("a"))).status_code == 200
    refused = await client.post(_url(started), headers=_auth("b"))
    assert refused.status_code == 409 and "already claimed" in refused.json()["detail"]

    # What it holds is private from here on.
    preview = (await client.get(_url(started))).json()
    assert (preview["status"], preview["inventory_name"], preview["item_names"]) == ("claimed", None, [])

    mine = await client.get("/api/items", headers={**_auth("a"), "X-Workspace-Id": str(ws)})
    assert mine.json()["total"] == 7
    keys = await client.get("/api/mcp-credentials", headers={**_auth("a"), "X-Workspace-Id": str(ws)})
    assert [k["name"] for k in keys.json()] == ["Started by Claude"]


async def test_claiming_without_keeping_the_agent(client, started):
    headers = {**_auth("a"), "X-Workspace-Id": str(started.claim.workspace_id)}
    assert (await client.post(_url(started), headers=headers, json={"keep_agent_access": False})).status_code == 200
    assert (await client.get("/api/mcp-credentials", headers=headers)).json() == []


async def test_expired(client, session, started):
    started.claim.expires_at = started.claim.created_at
    await session.commit()
    preview = (await client.get(_url(started))).json()
    assert (preview["status"], preview["item_names"]) == ("expired", [])
    url = _url(started)
    assert (await client.post(url, headers=_auth("a"))).status_code == 410


async def test_registering_to_claim_gives_both_workspaces(client, started):
    registered = await client.post("/api/auth/register", json={"email": "a@example.com", "password": "long enough"})
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    await client.post(_url(started), headers=headers)
    names = [m["workspace"]["name"] for m in (await client.get("/api/workspaces", headers=headers)).json()]
    assert sorted(names) == ["Garage", "a@example.com's Workspace"]
