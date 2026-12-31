"""The link anyone can use to become a borrower."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core import config
from app.database import get_session
from app.main import app
from app.models import MembershipRole
from app.services import join_links, workspaces


@pytest.fixture
async def client(session):
    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
async def owner(client):
    reply = await client.post("/api/auth/register", json={"email": "olive@example.com", "password": "correct horse"})
    return {"Authorization": f"Bearer {reply.json()['access_token']}"}


async def _token(client, owner):
    return (await client.post("/api/join-link", headers=owner)).json()["url"].rsplit("/", 1)[1]


NEW = {"name": " Bo Diddley ", "email": "Bo@Example.com", "password": "correct horse"}


async def test_it_starts_off_and_can_be_replaced_and_turned_off(client, owner, monkeypatch):
    monkeypatch.setattr(config, "FRONTEND_URL", "https://things.example/")
    assert (await client.get("/api/join-link", headers=owner)).json() == {"url": None, "qr": None}
    first = (await client.post("/api/join-link", headers=owner)).json()
    assert first["url"].startswith("https://things.example/join/") and first["qr"].startswith("data:image/svg")
    assert (await client.get("/api/join-link", headers=owner)).json() == first

    old = first["url"].rsplit("/", 1)[1]
    new = await _token(client, owner)
    assert (await client.get(f"/api/join/{old}")).status_code == 404
    assert (await client.post(f"/api/join/{old}", json=NEW)).status_code == 400
    assert (await client.get(f"/api/join/{new}")).status_code == 200
    await client.delete("/api/join-link", headers=owner)
    assert (await client.get(f"/api/join/{new}")).status_code == 404
    assert (await client.get("/api/join/None")).status_code == 404


async def test_strangers_join_as_borrowers_whatever_the_plan(client, owner, monkeypatch):
    monkeypatch.setattr(config, "FREE_MAX_MEMBERS", 1)
    token = await _token(client, owner)
    for number in range(3):
        reply = await client.post(f"/api/join/{token}", json={**NEW, "email": f"p{number}@example.com", "role": "owner"})
        assert reply.status_code == 200
    joined = {"Authorization": f"Bearer {reply.json()['access_token']}"}
    [membership] = (await client.get("/api/workspaces", headers=joined)).json()
    assert membership["role"] == "borrower" and membership["workspace"]["id"] == reply.json()["workspace_id"]
    assert (await client.get("/api/items", headers=joined)).status_code == 200
    assert (await client.get("/api/join-link", headers=joined)).status_code == 403
    members = (await client.get("/api/members", headers=owner)).json()
    assert [m["name"] for m in members if m["role"] == "borrower"] == ["Bo Diddley"] * 3


async def test_someone_with_an_account_signs_in_first(client, owner, session):
    token = await _token(client, owner)
    reply = await client.post("/api/auth/register", json={"email": "bo@example.com", "password": "correct horse"})
    bo = {"Authorization": f"Bearer {reply.json()['access_token']}"}
    # Knowing an address, even with its password, isn't a way past sign-in.
    taken = await client.post(f"/api/join/{token}", json=NEW)
    assert taken.status_code == 400 and "already exists" in taken.json()["detail"]

    here = (await client.post(f"/api/join/{token}", json={"name": "Bo"}, headers=bo)).json()["workspace_id"]
    roles = {m["workspace"]["id"]: m["role"] for m in (await client.get("/api/workspaces", headers=bo)).json()}
    assert len(roles) == 2 and roles[here] == "borrower"


async def test_the_page_does_not_show_the_owners_email(client, owner, session):
    token = await _token(client, owner)
    assert (await client.get(f"/api/join/{token}")).json() == {"workspace_name": None}
    (await join_links.find_workspace(session, token)).name = "Makers of Town"
    await session.commit()
    assert (await client.get(f"/api/join/{token}")).json() == {"workspace_name": "Makers of Town"}


async def test_joining_again_changes_nothing(client, owner, session):
    token = await _token(client, owner)
    workspace_id = (await client.post(f"/api/join/{token}", json={"name": "Me"}, headers=owner)).json()["workspace_id"]
    olive = await workspaces.get_user_by_email(session, "olive@example.com")
    membership = await workspaces.get_membership(session, olive.id, workspace_id)
    assert (membership.role, membership.name) == (MembershipRole.owner, None)


@pytest.mark.parametrize("wrong", [{"name": " "}, {"name": None}])
async def test_a_name_is_needed(client, owner, wrong):
    token = await _token(client, owner)
    assert (await client.post(f"/api/join/{token}", json={**NEW, **wrong})).status_code == 422


async def test_the_operators_address_cannot_be_taken_this_way(client, owner, session, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_EMAILS", frozenset({"bo@example.com"}))
    token = await _token(client, owner)
    assert (await client.post(f"/api/join/{token}", json=NEW)).status_code == 400
    assert await workspaces.get_user_by_email(session, "bo@example.com") is None


async def test_links_are_not_shared_between_workspaces(session, workspace_id, other_workspace_id):
    mine = await join_links.renew(session, workspace_id)
    theirs = await join_links.renew(session, other_workspace_id)
    await join_links.turn_off(session, other_workspace_id)
    assert (await join_links.find_workspace(session, mine)).id == workspace_id
    assert await join_links.find_workspace(session, theirs) is None
