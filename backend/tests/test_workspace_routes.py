"""Exercises get_current_workspace (app/auth/workspace.py) through the real
FastAPI request pipeline - the piece that specifically enforces "never trust
a client-supplied workspace id on its own". test_workspace_isolation.py
proves the service layer itself is scoped correctly; this proves the auth
dependency that sits in front of every route resolves the right workspace
(or refuses to) for a given authenticated user.
"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.auth.oauth import get_current_user
from app.database import get_session
from app.main import app
from app.models import Membership, MembershipRole, User, Workspace
from app.schemas import ItemCreate
from app.services import items as items_service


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


@pytest.fixture
async def two_workspaces(session):
    ws_a = Workspace(name="Workspace A")
    ws_b = Workspace(name="Workspace B")
    session.add_all([ws_a, ws_b])
    await session.commit()

    user_a = User(username="user_a")
    user_b = User(username="user_b")
    session.add_all([user_a, user_b])
    await session.commit()

    session.add_all(
        [
            Membership(user_id=user_a.id, workspace_id=ws_a.id, role=MembershipRole.owner),
            Membership(user_id=user_b.id, workspace_id=ws_b.id, role=MembershipRole.owner),
        ]
    )
    await session.commit()

    item = await items_service.create_item(session, ws_a.id, ItemCreate(name="Hammer"))

    return {"workspace_a": ws_a.id, "workspace_b": ws_b.id, "item_id": item.id}


async def test_user_sees_their_own_workspace_automatically(client, two_workspaces):
    _login_as("user_a")
    resp = await client.get("/api/items")
    assert resp.status_code == 200
    assert resp.json()["total"] == 1


async def test_user_cannot_read_another_workspaces_item(client, two_workspaces):
    _login_as("user_b")
    resp = await client.get(f"/api/items/{two_workspaces['item_id']}")
    assert resp.status_code == 404


async def test_user_cannot_list_another_workspace_via_explicit_header(client, two_workspaces):
    _login_as("user_a")
    resp = await client.get("/api/items", headers={"X-Workspace-Id": str(two_workspaces["workspace_b"])})
    assert resp.status_code == 404


async def test_nonexistent_workspace_id_404s_identically_to_not_a_member(client, two_workspaces):
    _login_as("user_a")
    resp = await client.get("/api/items", headers={"X-Workspace-Id": "999999"})
    assert resp.status_code == 404
    not_a_member_resp = await client.get(
        "/api/items", headers={"X-Workspace-Id": str(two_workspaces["workspace_b"])}
    )
    assert not_a_member_resp.status_code == 404
    assert resp.json() == not_a_member_resp.json()


async def test_brand_new_user_with_no_membership_gets_404_once_multiple_workspaces_exist(
    client, two_workspaces
):
    _login_as("brand_new_user")
    resp = await client.get("/api/items")
    assert resp.status_code == 404


async def test_workspaces_endpoint_lists_only_the_callers_membership(client, two_workspaces):
    _login_as("user_a")
    resp = await client.get("/api/workspaces")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["workspace"]["id"] == two_workspaces["workspace_a"]
    assert body[0]["role"] == "owner"
