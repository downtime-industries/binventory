"""Items that only trained people can take, whichever way they borrow."""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import mcp_server
from app.auth.oauth import get_caller
from app.database import get_session
from app.main import app
from app.models import Loan, MCPCredentialScope, Membership, MembershipRole, TrainedPerson
from app.schemas import ItemCreate
from app.services import desks, items, lending, mcp_credentials, trainings, workspaces
from app.services.items import ItemError

ROLES = {"olive@example.com": MembershipRole.owner, "mel": MembershipRole.member, "bo": MembershipRole.borrower}


@pytest.fixture
async def people(session, workspace_id):
    users = {}
    for username, role in ROLES.items():
        users[username] = await workspaces.get_or_create_user(session, username)
        session.add(Membership(user_id=users[username].id, workspace_id=workspace_id, role=role))
    await session.commit()
    return users


@pytest.fixture
async def client(session, people):
    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
def as_(client):
    def sign_in(username):
        app.dependency_overrides[get_caller] = lambda: username
        return client

    return sign_in


@pytest.fixture
async def laser(session, workspace_id):
    return await trainings.save_training(session, workspace_id, "Laser cutter")


@pytest.fixture
async def cutter(session, workspace_id, laser):
    return await items.create_item(
        session, workspace_id, ItemCreate(name="Cutter", area="Shop", quantity=3, training_id=laser.id)
    )


async def _loans(session):
    return await session.scalar(select(func.count()).select_from(Loan))


async def test_a_borrower_needs_the_training(session, as_, people, laser, cutter):
    path = f"/api/items/{cutter.id}"
    seen = (await as_("bo").get(path)).json()
    assert seen["training"] == {"id": laser.id, "name": "Laser cutter"}
    refused = await as_("bo").post(f"{path}/check-out", json={"quantity": 1})
    assert refused.status_code == 400 and '"Laser cutter"' in refused.json()["detail"]
    assert await _loans(session) == 0
    assert (await as_("bo").get(path)).json()["available"] == 3

    key = f"/api/trainings/{laser.id}/people/m{people['bo'].id}"
    assert (await as_("mel").put(key)).status_code == 200
    assert (await as_("mel").put(key)).status_code == 200  # again does nothing
    assert (await as_("bo").post(f"{path}/check-out", json={"quantity": 1})).status_code == 200

    # Taking it away again stops the next loan, but they can still return this one.
    assert (await as_("mel").delete(key)).status_code == 200
    assert (await as_("bo").post(f"{path}/check-out", json={"quantity": 1})).status_code == 400
    assert (await as_("bo").post(f"{path}/check-in", json={})).status_code == 200


async def test_staff_need_it_too_for_themselves_and_whoever_they_lend_to(session, as_, workspace_id, people, laser, cutter):
    path = f"/api/items/{cutter.id}/check-out"
    sam = await desks.add_person(session, workspace_id, "Sam")
    for body in ({"quantity": 1}, *({"borrower": who, "quantity": 1} for who in ("Sam", "bo", "A stranger"))):
        assert (await as_("olive@example.com").post(path, json=body)).status_code == 400, body
    assert await _loans(session) == 0

    for key in (f"p{sam.id}", f"m{people['bo'].id}", f"m{people['olive@example.com'].id}"):
        assert await trainings.mark_trained(session, workspace_id, laser.id, key)
    for body, name in (({"quantity": 1}, "olive@example.com"), ({"borrower": "sam", "quantity": 1}, "Sam"), ({"borrower": "BO", "quantity": 1}, "bo")):
        reply = await as_("olive@example.com").post(path, json=body)
        assert reply.json()["loans"][-1]["borrower_name"] == name


async def test_a_name_that_could_be_someone_else_is_not_trusted(session, workspace_id, people, laser, cutter):
    """A member who goes by a trained person's name isn't them."""
    sam = await desks.add_person(session, workspace_id, "Sam")
    await trainings.mark_trained(session, workspace_id, laser.id, f"p{sam.id}")
    membership = await workspaces.get_membership(session, people["bo"].id, workspace_id)
    membership.name = "Sam"
    await session.commit()
    borrower = await lending.find_borrower(session, workspace_id, "Sam")
    assert (borrower.user_id, borrower.person_id) == (people["bo"].id, None)
    with pytest.raises(ItemError):
        await items.check_out_item(session, workspace_id, cutter.id, borrower=borrower)
    with pytest.raises(ItemError):
        await items.check_out_item(session, workspace_id, cutter.id, borrower=lending.Borrower(name="Sam"))


async def test_at_the_front_desk(session, client, workspace_id, people, laser, cutter):
    _, token = await desks.create_desk(session, workspace_id, "Door")
    desk = {"Authorization": f"Bearer {token}"}
    path = f"/api/desk/items/{cutter.id}"
    assert (await client.get(path, headers=desk)).json()["training"] == "Laser cutter"
    olive, new = f"m{people['olive@example.com'].id}", (await client.post("/api/desk/people", json={"name": "Sam"}, headers=desk)).json()["key"]
    for key in (olive, new):
        refused = await client.post(f"{path}/check-out", json={"person": key}, headers=desk)
        assert refused.status_code == 400
        assert "Laser cutter" in refused.json()["detail"] and "@" not in refused.json()["detail"]
    await trainings.mark_trained(session, workspace_id, laser.id, new)
    assert (await client.post(f"{path}/check-out", json={"person": new}, headers=desk)).status_code == 200

    # Taking your name off and adding it again starts over.
    await desks.delete_person(session, workspace_id, int(new[1:]))
    again = (await client.post("/api/desk/people", json={"name": "Sam"}, headers=desk)).json()["key"]
    assert (await client.post(f"{path}/check-out", json={"person": again}, headers=desk)).status_code == 400
    assert (await client.get("/api/trainings", headers=desk)).status_code == 401


async def test_agents_are_held_to_it(engine, session, workspace_id, people, laser, cutter, monkeypatch):
    monkeypatch.setattr(mcp_server, "AsyncSessionLocal", async_sessionmaker(engine, expire_on_commit=False))
    for user, is_borrower in ((people["bo"].id, True), (people["mel"].id, False), (None, False)):
        ctx = mcp_server._MCPAuthContext(
            workspace_id=workspace_id, scope=mcp_server.MCPCredentialScope.read_write, user_id=user, is_borrower=is_borrower
        )
        reset = mcp_server._mcp_auth_ctx.set(ctx)
        try:
            assert (await mcp_server.get_item(item_id=cutter.id))["item"]["needs_training"] == "Laser cutter"
            with pytest.raises(ValueError, match="Laser cutter"):
                await mcp_server.check_out_item(item_id=cutter.id, quantity=1)
            if user:
                await trainings.mark_trained(session, workspace_id, laser.id, f"m{user}")
                assert (await mcp_server.check_out_item(item_id=cutter.id, quantity=1))["checked_out"]["loans"]
        finally:
            mcp_server._mcp_auth_ctx.reset(reset)


async def test_managing_them(session, as_, workspace_id, people):
    mel = as_("mel")
    made = (await mel.post("/api/trainings", json={"name": " Table saw "})).json()
    assert made["name"] == "Table saw"
    assert (await mel.post("/api/trainings", json={"name": "table SAW"})).status_code == 400
    assert (await mel.post("/api/trainings", json={"name": " "})).status_code == 422
    path = f"/api/trainings/{made['id']}"
    assert (await mel.put(path, json={"name": "Table Saw"})).json()["name"] == "Table Saw"
    everyone = (await mel.get("/api/trainings/people")).json()
    assert {person["name"] for person in everyone} == set(ROLES)
    await mel.put(f"{path}/people/m{people['mel'].id}")
    await items.create_item(session, workspace_id, ItemCreate(name="Saw", training_id=made["id"]))
    [listed] = (await mel.get("/api/trainings")).json()
    assert (listed["item_count"], [p["name"] for p in listed["people"]]) == (1, ["mel"])

    assert (await mel.put(f"{path}/people/p999")).status_code == 404
    assert (await mel.put(f"{path}/people/x1")).status_code == 422
    assert (await mel.put("/api/trainings/999", json={"name": "x"})).status_code == 404
    for method, url in (("GET", ""), ("GET", "/people"), ("POST", ""), ("PUT", f"/{made['id']}"), ("DELETE", f"/{made['id']}"), ("PUT", f"/{made['id']}/people/m{people['bo'].id}")):
        assert (await as_("bo").request(method, f"/api/trainings{url}", json={"name": "x"})).status_code == 403


async def test_setting_it_on_an_item(session, as_, workspace_id, other_workspace_id, laser):
    mel = as_("mel")
    item = await items.create_item(session, workspace_id, ItemCreate(name="Cutter"))
    path = f"/api/items/{item.id}"
    assert item.training is None
    assert (await mel.put(path, json={"training_id": laser.id})).json()["training"]["id"] == laser.id
    assert (await mel.put(path, json={"name": "Big cutter"})).json()["training"]["id"] == laser.id
    assert (await mel.put(path, json={"training_id": ""})).json()["training"] is None

    theirs = await trainings.save_training(session, other_workspace_id, "Theirs")
    assert (await mel.put(path, json={"training_id": theirs.id})).status_code == 400
    assert (await mel.post("/api/items", json={"name": "x", "training_id": theirs.id})).status_code == 400
    assert (await mel.put(f"/api/trainings/{theirs.id}", json={"name": "x"})).status_code == 404
    assert (await mel.delete(f"/api/trainings/{theirs.id}")).status_code == 404
    # The same name is fine in another workspace, and people don't cross over.
    assert await trainings.save_training(session, other_workspace_id, "Laser cutter")
    member = await session.scalar(select(Membership).where(Membership.workspace_id == workspace_id))
    assert not await trainings.mark_trained(session, other_workspace_id, theirs.id, f"m{member.user_id}")


async def test_what_ends_a_training(session, workspace_id, people, laser, cutter):
    async def trained():
        return await session.scalar(select(func.count()).select_from(TrainedPerson))

    sam = await desks.add_person(session, workspace_id, "Sam")
    for key in (f"p{sam.id}", f"m{people['bo'].id}", f"m{people['mel'].id}"):
        await trainings.mark_trained(session, workspace_id, laser.id, key)
    await desks.delete_person(session, workspace_id, sam.id)
    assert await trained() == 2
    await workspaces.remove_member(session, workspace_id, people["bo"].id)
    assert await trained() == 1

    # Deleting the training itself leaves its items open to everyone.
    assert await trainings.delete_training(session, workspace_id, laser.id)
    assert await trained() == 0
    assert (await items.get_item(session, workspace_id, cutter.id)).training is None
    out = await items.check_out_item(session, workspace_id, cutter.id, borrower=lending.Borrower(name="Anyone"))
    assert out.loans


async def test_a_token_works_but_sees_no_addresses(session, client, workspace_id, people, laser):
    _, token = await mcp_credentials.create_credential(session, workspace_id, "LMS", MCPCredentialScope.read_write)
    auth = {"Authorization": f"Bearer {token}"}
    olive = people["olive@example.com"].id
    assert (await client.put(f"/api/trainings/{laser.id}/people/m{olive}", headers=auth)).status_code == 200
    for path in ("/api/trainings", "/api/trainings/people"):
        reply = await client.get(path, headers=auth)
        assert "olive" in reply.text and "@" not in reply.text


async def test_there_is_a_limit(session, workspace_id, laser, monkeypatch):
    monkeypatch.setattr(trainings, "MAX_TRAININGS", 1)
    with pytest.raises(trainings.TrainingError):
        await trainings.save_training(session, workspace_id, "One more")


async def test_marking_someone_twice_at_once(engine, session, workspace_id, people, laser):
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def mark():
        async with sessions() as own:
            return await trainings.mark_trained(own, workspace_id, laser.id, f"m{people['bo'].id}")

    assert all(await asyncio.gather(*(mark() for _ in range(5))))
    assert await session.scalar(select(func.count()).select_from(TrainedPerson)) == 1
