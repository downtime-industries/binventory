"""Front desk mode: a shared tablet that can only lend and return."""

from datetime import datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core import config
from app.database import get_session
from app.main import app
from app.models import Desk, Loan, WebhookDelivery
from app.routes import desks as desk_routes
from app.auth.desk import get_desk
from app.schemas import ItemCreate
from app.services import desks, items, lending, webhooks, workspaces


@pytest.fixture
async def client(session):
    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _account(client, email):
    reply = await client.post("/api/auth/register", json={"email": email, "password": "correct horse"})
    return {"Authorization": f"Bearer {reply.json()['access_token']}"}


@pytest.fixture
async def owner(client):
    return await _account(client, "olive@example.com")


@pytest.fixture
async def here(client, owner):
    return (await client.get("/api/workspaces", headers=owner)).json()[0]["workspace"]["id"]


async def _new_desk(client, headers):
    created = (await client.post("/api/desks", json={"name": "Door"}, headers=headers)).json()
    return created, {"Authorization": f"Bearer {created['url'].split('#')[1]}"}


@pytest.fixture
async def desk(client, owner):
    return (await _new_desk(client, owner))[1]


@pytest.fixture
async def clamps(session, here):
    data = ItemCreate(name="Clamps", area="Shop", container="Wall", quantity=5, cost=12, serial_number="SN-1", description="secret")
    return await items.create_item(session, here, data)


async def _person(client, desk, name="Sam"):
    return (await client.post("/api/desk/people", json={"name": name}, headers=desk)).json()["key"]


async def test_someone_without_an_account_borrows_and_returns(client, session, here, desk, clamps):
    await lending.set_loan_days(session, here, 7)
    await webhooks.create_webhook(session, here, "https://hooks.example/x", ["item.checked_out", "item.returned"])
    sam = await _person(client, desk, " Sam ")
    path = f"/api/desk/items/{clamps.id}"

    out = (await client.post(f"{path}/check-out", json={"person": sam, "quantity": 5}, headers=desk)).json()
    [loan] = out["loans"]
    due = (datetime.utcnow().date() + timedelta(days=7)).isoformat()
    assert out == {
        "id": clamps.id, "name": "Clamps", "place": "Shop > Wall", "quantity": 5, "available": 0,
        "loans": [{"id": loan["id"], "quantity": 5, "borrower_name": "Sam", "due_on": due}],
        "training": None,
    }
    assert (await client.get(path, headers=desk)).json() == out

    back = (await client.post(f"{path}/check-in", json={"loan_id": loan["id"], "quantity": 2}, headers=desk)).json()
    assert (back["available"], back["loans"][0]["quantity"]) == (2, 3)
    assert (await client.post(f"{path}/check-in", json={"loan_id": loan["id"]}, headers=desk)).json()["loans"] == []
    events = (await session.scalars(select(WebhookDelivery.event).order_by(WebhookDelivery.id))).all()
    assert events == ["item.checked_out", "item.returned", "item.returned"]


async def test_one_is_taken_unless_they_say_more(client, desk, clamps):
    sam = await _person(client, desk)
    path = f"/api/desk/items/{clamps.id}/check-out"
    assert (await client.post(path, json={"person": sam}, headers=desk)).json()["available"] == 4
    assert (await client.post(path, json={"person": sam, "quantity": 5}, headers=desk)).status_code == 400


async def test_a_member_can_pick_their_name_and_no_email_is_shown(client, session, here, owner, desk, clamps):
    olive = await workspaces.get_user_by_email(session, "olive@example.com")
    [person] = (await client.get("/api/desk/people", headers=desk)).json()
    assert person == {"key": f"m{olive.id}", "name": "olive"}
    out = await client.post(f"/api/desk/items/{clamps.id}/check-out", json={"person": person["key"]}, headers=desk)
    assert out.json()["loans"][0]["borrower_name"] == "olive"
    assert (await session.scalar(select(Loan))).borrower_user_id == olive.id
    info = (await client.get("/api/desk", headers=desk)).json()
    assert info == {"name": "Door", "workspace_name": None}


async def test_finding_something_by_name(client, desk, clamps):
    [found] = (await client.get("/api/desk/items", params={"search": "clamp"}, headers=desk)).json()
    assert found["id"] == clamps.id and "cost" not in found and "secret" not in str(found)
    assert (await client.get("/api/desk/items", headers=desk)).status_code == 422


async def test_names_on_the_list_are_all_different(client, owner, desk):
    await _person(client, desk, "Sam")
    for taken in ("sam", "Olive"):
        reply = await client.post("/api/desk/people", json={"name": taken}, headers=desk)
        assert reply.status_code == 400 and "add a last name" in reply.json()["detail"]
    for wrong in (" ", "a@b.com", "x" * 101):
        assert (await client.post("/api/desk/people", json={"name": wrong}, headers=desk)).status_code == 422


async def test_staff_manage_the_names(client, session, owner, desk, clamps):
    sam = (await client.post("/api/people", json={"name": "Sam"}, headers=owner)).json()
    assert (await client.get("/api/people", headers=owner)).json() == [sam]
    body = {"person": f"p{sam['id']}"}
    path = f"/api/desk/items/{clamps.id}/check-out"
    assert (await client.post(path, json=body, headers=desk)).status_code == 200
    assert (await client.delete(f"/api/people/{sam['id']}", headers=owner)).status_code == 200
    assert (await client.delete(f"/api/people/{sam['id']}", headers=owner)).status_code == 404
    assert (await client.post(path, json=body, headers=desk)).status_code == 400
    assert (await session.scalar(select(Loan))).borrower_name == "Sam"


async def test_the_link_is_shown_once_and_stops_when_removed(client, session, owner, monkeypatch):
    monkeypatch.setattr(config, "FRONTEND_URL", "https://things.example/")
    created, desk = await _new_desk(client, owner)
    assert created["url"].startswith("https://things.example/desk#bvdesk_") and created["qr"].startswith("data:image/svg")
    assert (await client.get("/api/desk", headers=desk)).status_code == 200
    [listed] = (await client.get("/api/desks", headers=owner)).json()
    assert set(listed) == {"id", "name", "created_at", "last_used_at"} and listed["last_used_at"]
    assert (await session.scalar(select(Desk))).token_hash not in created["url"]
    assert (await client.delete(f"/api/desks/{listed['id']}", headers=owner)).status_code == 200
    assert (await client.get("/api/desk", headers=desk)).status_code == 401


async def test_the_tablet_reaches_nothing_else(client, desk, clamps):
    for method, path in [
        ("GET", "/api/items"), ("GET", f"/api/items/{clamps.id}"), ("GET", "/api/loans"), ("GET", "/api/members"),
        ("GET", "/api/people"), ("GET", "/api/desks"), ("POST", "/api/desks"), ("GET", "/api/workspaces"),
        ("DELETE", f"/api/items/{clamps.id}"), ("POST", f"/api/items/{clamps.id}/check-out"),
    ]:
        assert (await client.request(method, path, headers=desk)).status_code == 401, path


def test_every_desk_route_checks_the_token():
    routes = [r for r in desk_routes.router.routes if r.path.split("/")[1] == "desk"]
    assert len(routes) == 7
    assert all(any(d.call is get_desk for d in r.dependant.dependencies) for r in routes)


async def test_an_account_is_not_a_desk(client, owner):
    assert (await client.get("/api/desk", headers=owner)).status_code == 401
    assert (await client.get("/api/desk")).status_code == 401


async def test_only_staff_and_owners_set_it_up(client, session, here, owner):
    link = (await client.post("/api/join-link", headers=owner)).json()["url"].rsplit("/", 1)[1]
    reply = await client.post(f"/api/join/{link}", json={"name": "Bo", "email": "bo@example.com", "password": "correct horse"})
    bo = {"Authorization": f"Bearer {reply.json()['access_token']}"}
    for method, path in [("GET", "/api/people"), ("POST", "/api/people"), ("GET", "/api/desks"), ("POST", "/api/desks")]:
        assert (await client.request(method, path, json={"name": "x"}, headers=bo)).status_code == 403


async def test_nothing_crosses_between_workspaces(client, session, owner, desk, clamps):
    other = await _account(client, "otto@example.com")
    _, other_desk = await _new_desk(client, other)
    theirs = await _person(client, other_desk, "Theo")
    sam = await _person(client, desk, "Sam")
    path = f"/api/desk/items/{clamps.id}"
    assert (await client.get(path, headers=other_desk)).status_code == 404
    assert (await client.post(f"{path}/check-out", json={"person": theirs}, headers=other_desk)).status_code == 404
    assert (await client.post(f"{path}/check-out", json={"person": theirs}, headers=desk)).status_code == 400
    otto = await workspaces.get_user_by_email(session, "otto@example.com")
    assert (await client.post(f"{path}/check-out", json={"person": f"m{otto.id}"}, headers=desk)).status_code == 400
    out = (await client.post(f"{path}/check-out", json={"person": sam}, headers=desk)).json()
    loan = {"loan_id": out["loans"][0]["id"]}
    assert (await client.post(f"{path}/check-in", json=loan, headers=other_desk)).status_code == 404
    assert (await client.get("/api/desk/items", params={"search": "clamps"}, headers=other_desk)).json() == []
    assert "Theo" not in (await client.get("/api/desk/people", headers=desk)).text
    [mine] = (await client.get("/api/desks", headers=owner)).json()
    assert (await client.delete(f"/api/desks/{mine['id']}", headers=other)).status_code == 404
    assert (await client.delete(f"/api/people/{sam[1:]}", headers=other)).status_code == 404


async def test_there_is_a_limit(client, desk, monkeypatch):
    monkeypatch.setattr(config, "API_REQUESTS_PER_MINUTE", 2)
    assert [(await client.get("/api/desk", headers=desk)).status_code for _ in range(3)] == [200, 200, 429]


async def test_too_many_of_either(session, workspace_id, monkeypatch):
    monkeypatch.setattr(desks, "MAX_DESKS", 1)
    monkeypatch.setattr(desks, "MAX_PEOPLE", 1)
    await desks.create_desk(session, workspace_id, "A")
    await desks.add_person(session, workspace_id, "Sam")
    with pytest.raises(desks.DeskError):
        await desks.create_desk(session, workspace_id, "B")
    with pytest.raises(desks.DeskError):
        await desks.add_person(session, workspace_id, "Kim")
