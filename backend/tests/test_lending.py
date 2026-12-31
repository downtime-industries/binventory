"""Borrowers, loans and due dates: who may do what, and what's remembered."""

import asyncio
from datetime import date, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import mcp_server, routes
from app.auth.oauth import get_caller
from app.auth.workspace import get_access, get_current_workspace, require_owner
from app.core import config
from app.database import get_session
from app.main import app
from app.models import Invitation, Loan, Membership, MembershipRole
from app.schemas import ItemCreate, LoanStatus
from app.services import account, items, lending, workspaces
from app.services.entitlements import EntitlementLimitError
from app.services.items import ItemError
from app.services.lending import Borrower

ROLES = {"olive": MembershipRole.owner, "mel": MembershipRole.member, "bo": MembershipRole.borrower, "bea": MembershipRole.borrower}


@pytest.fixture
async def people(session, workspace_id):
    """An owner, a member and two borrowers, by username."""
    users = {}
    for username, role in ROLES.items():
        users[username] = await workspaces.get_or_create_user(session, username)
        session.add(Membership(user_id=users[username].id, workspace_id=workspace_id, role=role))
    await session.commit()
    return users


@pytest.fixture
async def as_(session, people):
    """as_("bo") is a client signed in as bo."""

    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:

        def sign_in(username):
            app.dependency_overrides[get_caller] = lambda: username
            return client

        yield sign_in
    app.dependency_overrides.clear()


async def _drill(session, workspace_id, **extra):
    data = ItemCreate(name="Drill", area="Shop", container="Shelf", bin="Bin 1", cost=120, serial_number="SN-1", **extra)
    return await items.create_item(session, workspace_id, data)


def _today():
    return datetime.utcnow().date()


# --- What a borrower can reach ---


def _uses(dependant, function) -> bool:
    return any(d.call is function or _uses(d, function) for d in dependant.dependencies)


def test_every_route_open_to_borrowers_is_on_this_list():
    """A route is closed to them unless it uses get_access on its own."""
    opened = {
        (method, route.path)
        for name in routes.__all__
        for route in getattr(routes, name).routes
        if _uses(route.dependant, get_access)
        and not _uses(route.dependant, get_current_workspace)
        and not _uses(route.dependant, require_owner)
        for method in route.methods
    }
    assert opened == {
        ("GET", "/items"),
        ("GET", "/items/{item_id}"),
        ("GET", "/items/checked-out"),
        ("GET", "/stats"),
        ("GET", "/search/autocomplete"),
        ("GET", "/locations"),
        ("GET", "/locations/{location_id}"),
        ("GET", "/tags"),
        ("GET", "/tags/{tag}"),
        ("GET", "/attachments/{attachment_id}/content"),
        ("GET", "/entitlements"),
        ("GET", "/lending"),
        ("GET", "/loans"),
        # Their own apps only.
        ("GET", "/connected-apps"),
        ("DELETE", "/connected-apps/{app_id}"),
        ("POST", "/items/{item_id}/check-out"),
        ("POST", "/items/{item_id}/check-in"),
        # Changes nothing here, and only counts for their own searches.
        ("POST", "/search/clicks"),
    }


async def test_borrowers_cannot_change_anything(session, workspace_id, as_, people):
    item = await _drill(session, workspace_id)
    bo = as_("bo")
    place = item.location.area.id
    attempts = [
        bo.post("/api/items", json={"name": "Mine"}),
        bo.put(f"/api/items/{item.id}", json={"name": "Mine"}),
        bo.delete(f"/api/items/{item.id}"),
        bo.post("/api/locations", json={"name": "Mine", "type": "area"}),
        bo.patch(f"/api/locations/{place}", json={"name": "Mine"}),
        bo.delete(f"/api/locations/{place}"),
        bo.post(f"/api/items/{item.id}/attachments", files={"file": b"x"}),
        bo.post("/api/labels", json={"location_ids": [place], "sheet": "avery-5163"}),
        bo.post("/api/report", json={"photos": False, "today": "2026-12-31"}),
        bo.get("/api/report"),
        bo.get("/api/members"),
        bo.post("/api/invitations", json={"email": "a@b.co"}),
        bo.patch(f"/api/members/{people['bo'].id}", json={"role": "owner"}),
        bo.delete(f"/api/members/{people['mel'].id}"),
        bo.put("/api/lending", json={"loan_days": 300}),
        bo.post("/api/mcp-credentials", json={"name": "a"}),
        bo.get("/api/webhooks"),
        bo.get("/api/join-link"),
        bo.post("/api/join-link"),
        bo.get("/api/labels/items"),
        bo.post("/api/webhooks", json={"url": "https://a.example", "events": ["item.created"]}),
    ]
    assert [(await a).status_code for a in attempts] == [403] * len(attempts)
    assert (await items.get_item(session, workspace_id, item.id)).name == "Drill"


async def test_borrowers_do_not_see_who_has_what_or_what_it_cost(session, workspace_id, as_):
    item = await _drill(session, workspace_id, tags=["tools"])
    await as_("bea").post(f"/api/items/{item.id}/check-out")
    bo = as_("bo")
    seen = [
        (await bo.get(f"/api/items/{item.id}")).json(),
        (await bo.get("/api/items")).json()["items"][0],
        (await bo.get("/api/tags/tools")).json()["items"][0],
    ]
    for one in seen:
        assert (one["cost"], one["serial_number"]) == (0, None)
        [loan] = one["loans"]
        assert (loan["borrower_name"], loan["borrower_user_id"], loan["mine"]) == (None, None, False)
    assert (await bo.get("/api/items/checked-out")).json() == []
    assert (await bo.get("/api/loans")).json() == {"loans": [], "total": 0}
    stats = (await bo.get("/api/stats")).json()
    assert (stats["total_value"], stats["checked_out_count"]) == (0, 0)

    mel = as_("mel")
    one = (await mel.get(f"/api/items/{item.id}")).json()
    assert (one["cost"], one["loans"][0]["borrower_name"]) == (120, "bea")
    assert (await mel.get("/api/stats")).json()["checked_out_count"] == 1


async def test_a_place_hides_the_same_from_borrowers(session, workspace_id, as_):
    item = await _drill(session, workspace_id)
    place = (await as_("bo").get(f"/api/locations/{item.location.area.id}")).json()
    assert (place["items"][0]["cost"], place["items"][0]["serial_number"]) == (0, None)


# --- Taking and returning ---


async def test_borrower_takes_and_returns(session, workspace_id, as_, people):
    item = await _drill(session, workspace_id)
    bo = as_("bo")
    out = (await bo.post(f"/api/items/{item.id}/check-out")).json()
    assert out["loans"][0]["mine"] is True and out["loans"][0]["borrower_user_id"] == people["bo"].id
    assert [i["id"] for i in (await bo.get("/api/items/checked-out")).json()] == [item.id]

    again = await bo.post(f"/api/items/{item.id}/check-out")
    assert again.status_code == 400
    elsewhere = await bo.post(f"/api/items/{item.id}/check-in", json={"area": "My house"})
    assert elsewhere.status_code == 403
    other = await as_("bea").post(f"/api/items/{item.id}/check-in", json={})
    assert other.status_code == 400 and "Someone else" in other.json()["detail"]

    back = await as_("bo").post(f"/api/items/{item.id}/check-in", json={})
    assert back.json()["location"]["bin"]["name"] == "Bin 1" and back.json()["loans"] == []
    history = (await as_("mel").get(f"/api/loans?item_id={item.id}")).json()
    assert history["total"] == 1 and history["loans"][0]["returned_at"]


async def test_borrower_cannot_take_for_someone_else(session, workspace_id, as_):
    item = await _drill(session, workspace_id)
    reply = await as_("bo").post(f"/api/items/{item.id}/check-out", json={"borrower": "bea"})
    assert reply.status_code == 403


async def test_member_lends_to_a_member_or_just_a_name(session, workspace_id, as_, people):
    await workspaces.update_member(session, workspace_id, people["bo"].id, name="Bo Diddley")
    drill, saw = await _drill(session, workspace_id), await _drill(session, workspace_id)
    mel = as_("mel")
    loan = (await mel.post(f"/api/items/{drill.id}/check-out", json={"borrower": "bo diddley"})).json()["loans"][0]
    assert (loan["borrower_user_id"], loan["borrower_name"]) == (people["bo"].id, "Bo Diddley")
    loan = (await mel.post(f"/api/items/{saw.id}/check-out", json={"borrower": " A visitor "})).json()["loans"][0]
    assert (loan["borrower_user_id"], loan["borrower_name"]) == (None, "A visitor")
    # The one it was lent to can return it, though someone else checked it out.
    assert (await as_("bo").post(f"/api/items/{drill.id}/check-in", json={})).status_code == 200


async def test_a_shared_name_is_not_linked_to_either(session, workspace_id, people):
    for username in ("bo", "bea"):
        await workspaces.update_member(session, workspace_id, people[username].id, name="Sam")
    assert await lending.find_borrower(session, workspace_id, "sam") == Borrower(name="sam")
    assert (await lending.find_borrower(session, workspace_id, "BO")).user_id == people["bo"].id


async def test_an_ordinary_check_out_still_needs_nothing(session, workspace_id, as_):
    item = await _drill(session, workspace_id)
    loan = (await as_("olive").post(f"/api/items/{item.id}/check-out")).json()["loans"][0]
    assert (loan["borrower_name"], loan["due_on"], loan["overdue"]) == ("olive", None, False)


async def test_only_one_of_two_at_once_gets_it(engine, session, workspace_id):
    item = await _drill(session, workspace_id)
    # As if another request had checked it out after this one looked.
    session.add(Loan(workspace_id=workspace_id, item_id=item.id, item_name="Drill", quantity=1, taken_at=datetime.utcnow()))
    await session.commit()
    async with async_sessionmaker(engine, expire_on_commit=False)() as late:
        with pytest.raises(ItemError, match="already checked out"):
            await items.check_out_item(late, workspace_id, item.id)


# --- Some of several ---


async def _bits(session, workspace_id, quantity=10):
    return await items.create_item(session, workspace_id, ItemCreate(name="Bits", area="Shop", quantity=quantity))


async def test_taking_some_leaves_the_rest_for_others(session, workspace_id, as_):
    item = await _bits(session, workspace_id)
    url = f"/api/items/{item.id}"
    out = (await as_("bo").post(f"{url}/check-out", json={"quantity": 2})).json()
    assert (out["quantity"], out["available"], out["loans"][0]["quantity"]) == (10, 8, 2)
    assert out["location"]["area"]["name"] == "Shop" and out["checked_out_at"] is None

    too_many = await as_("bea").post(f"{url}/check-out", json={"quantity": 9})
    assert too_many.status_code == 400 and "only 8 left" in too_many.json()["detail"]
    # The rest, which leaves none in its place.
    out = (await as_("bea").post(f"{url}/check-out")).json()
    assert (out["available"], out["location"]) == (0, None) and out["checked_out_from"]["area"]["name"] == "Shop"
    assert (await as_("mel").post(f"{url}/check-out", json={"quantity": 1})).status_code == 400

    assert [len((await as_(who).get("/api/items/checked-out")).json()) for who in ("bo", "mel")] == [1, 1]
    assert [(await as_(who).get("/api/stats")).json()["checked_out_count"] for who in ("bo", "mel")] == [1, 2]

    # One person bringing theirs back is enough to put it in its place again.
    back = (await as_("bo").post(f"{url}/check-in", json={})).json()
    assert (back["available"], back["location"]["area"]["name"], back["checked_out_at"]) == (2, "Shop", None)
    assert [loan["quantity"] for loan in back["loans"]] == [8]


async def test_bringing_back_some(session, workspace_id, as_):
    item = await _bits(session, workspace_id)
    url = f"/api/items/{item.id}"
    bo = as_("bo")
    await bo.post(f"{url}/check-out", json={"quantity": 5})
    assert (await bo.post(f"{url}/check-in", json={"quantity": 6})).status_code == 400
    back = (await bo.post(f"{url}/check-in", json={"quantity": 2})).json()
    assert (back["available"], back["loans"][0]["quantity"]) == (7, 3)
    history = (await bo.get("/api/loans?status=returned")).json()
    assert [loan["quantity"] for loan in history["loans"]] == [2]
    assert (await bo.post(f"{url}/check-in", json={"quantity": 3})).json()["available"] == 10
    assert sum(loan["quantity"] for loan in (await bo.get("/api/loans")).json()["loans"]) == 5


async def test_whose_are_back_has_to_be_clear(session, workspace_id, as_):
    item = await _bits(session, workspace_id)
    url = f"/api/items/{item.id}"
    bos = (await as_("bo").post(f"{url}/check-out", json={"quantity": 1})).json()["loans"][0]["id"]
    beas = (await as_("bea").post(f"{url}/check-out", json={"quantity": 1})).json()["loans"][1]["id"]
    unclear = await as_("mel").post(f"{url}/check-in", json={})
    assert unclear.status_code == 400 and "loan_id" in unclear.json()["detail"]
    theirs = await as_("bo").post(f"{url}/check-in", json={"loan_id": beas})
    assert theirs.status_code == 400 and "Someone else" in theirs.json()["detail"]
    left = (await as_("mel").post(f"{url}/check-in", json={"loan_id": bos})).json()["loans"]
    assert [loan["id"] for loan in left] == [beas]
    assert (await as_("mel").post(f"{url}/check-in", json={"loan_id": bos})).status_code == 400


async def test_the_total_cannot_drop_below_what_is_out(session, workspace_id, as_):
    item = await _bits(session, workspace_id, 5)
    url, mel = f"/api/items/{item.id}", as_("mel")
    await mel.post(f"{url}/check-out", json={"quantity": 3})
    assert (await mel.put(url, json={"quantity": 2})).status_code == 400
    # Exactly what's out: none are left in its place. Buying more puts it back.
    assert (await mel.put(url, json={"quantity": 3})).json()["location"] is None
    more = (await mel.put(url, json={"quantity": 6})).json()
    assert (more["available"], more["location"]["area"]["name"]) == (3, "Shop")


async def test_moving_what_is_partly_out_ends_nothing(session, workspace_id, as_):
    item = await _bits(session, workspace_id, 2)
    url, mel = f"/api/items/{item.id}", as_("mel")
    await mel.post(f"{url}/check-out", json={"quantity": 1, "borrower": "Sam"})
    assert (await mel.post(f"{url}/check-in", json={"area": "Attic"})).status_code == 400
    moved = (await mel.put(url, json={"area": "Attic"})).json()
    assert moved["location"]["area"]["name"] == "Attic" and len(moved["loans"]) == 1
    # All out, to two people: an edit can't say whose are back.
    await mel.post(f"{url}/check-out", json={"borrower": "Kim"})
    assert (await mel.put(url, json={"area": "Shed"})).status_code == 400


async def test_nothing_left_to_take(session, workspace_id, as_):
    item = await _bits(session, workspace_id, 0)
    reply = await as_("mel").post(f"/api/items/{item.id}/check-out")
    assert reply.status_code == 400 and "none left" in reply.json()["detail"]
    for bad in (0, -1):
        assert (await as_("mel").post(f"/api/items/{item.id}/check-out", json={"quantity": bad})).status_code == 422


async def test_a_rush_never_lends_more_than_there_are(engine, session, workspace_id):
    item = await _bits(session, workspace_id, 5)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def take(name):
        async with factory() as own:
            try:
                await items.check_out_item(own, workspace_id, item.id, Borrower(name=name), quantity=2)
                return 2
            except ItemError:
                return 0

    assert sum(await asyncio.gather(*(take(f"p{i}") for i in range(6)))) == 4
    session.expire_all()
    after = await items.get_item(session, workspace_id, item.id)
    assert (after.available, len(after.loans)) == (1, 2)


# --- Due dates ---


async def test_due_dates_follow_the_workspace(session, workspace_id, as_):
    a, b, c = [await _drill(session, workspace_id) for _ in range(3)]
    olive = as_("olive")
    assert (await olive.put("/api/lending", json={"loan_days": 7})).json() == {"loan_days": 7}
    week = _today() + timedelta(days=7)
    assert (await olive.post(f"/api/items/{a.id}/check-out")).json()["loans"][0]["due_on"] == week.isoformat()
    never = await olive.post(f"/api/items/{b.id}/check-out", json={"due_on": None})
    assert never.json()["loans"][0]["due_on"] is None

    bo = as_("bo")
    late = (week + timedelta(days=5)).isoformat()
    assert (await bo.post(f"/api/items/{c.id}/check-out", json={"due_on": late})).status_code == 400
    # A borrower can't opt out of the limit either.
    assert (await bo.post(f"/api/items/{c.id}/check-out", json={"due_on": None})).json()["loans"][0][
        "due_on"
    ] == week.isoformat()


async def test_due_date_must_not_have_passed(session, workspace_id, as_):
    item = await _drill(session, workspace_id)
    reply = await as_("mel").post(f"/api/items/{item.id}/check-out", json={"due_on": "2020-01-01"})
    assert reply.status_code == 400
    assert (await items.get_item(session, workspace_id, item.id)).checked_out_at is None


@pytest.mark.parametrize("days", [0, 366, "soon"])
async def test_loan_length_is_checked(as_, days):
    assert (await as_("olive").put("/api/lending", json={"loan_days": days})).status_code == 422


async def test_overdue_and_more_time(session, workspace_id, as_):
    item = await _drill(session, workspace_id)
    await items.check_out_item(session, workspace_id, item.id, Borrower(name="Sam"))
    [loan] = await lending.get_open_loans(session, workspace_id, item.id)
    loan.due_on = date(2020, 1, 1)
    await session.commit()

    mel = as_("mel")
    late = (await mel.get("/api/loans?status=overdue")).json()
    assert late["total"] == 1 and late["loans"][0]["overdue"] is True
    more = await mel.patch(f"/api/loans/{loan.id}", json={"due_on": (_today() + timedelta(days=3)).isoformat()})
    assert more.json()["overdue"] is False
    assert (await mel.get("/api/loans?status=overdue")).json()["total"] == 0
    assert (await as_("bo").patch(f"/api/loans/{loan.id}", json={"due_on": None})).status_code == 403

    await items.check_in_item(session, workspace_id, item.id)
    assert (await as_("mel").patch(f"/api/loans/{loan.id}", json={"due_on": None})).status_code == 400


def test_not_overdue_until_the_day_is_over_everywhere():
    def due(days):
        return Loan(due_on=_today() + timedelta(days=days), returned_at=None)

    assert not lending.is_overdue(due(0)) and lending.is_overdue(due(-2))
    assert not lending.is_overdue(Loan(due_on=date(2020, 1, 1), returned_at=datetime.utcnow()))


# --- History ---


async def test_putting_it_away_by_editing_ends_the_loan(session, workspace_id, as_):
    item = await _drill(session, workspace_id)
    await as_("mel").post(f"/api/items/{item.id}/check-out")
    await as_("mel").put(f"/api/items/{item.id}", json={"bin": "Bin 9"})
    assert await lending.get_open_loans(session, workspace_id, item.id) == []
    # And it can go out again.
    assert (await as_("mel").post(f"/api/items/{item.id}/check-out")).status_code == 200


async def test_history_outlives_the_item(session, workspace_id, as_):
    item = await _drill(session, workspace_id)
    await as_("bo").post(f"/api/items/{item.id}/check-out")
    assert (await as_("mel").delete(f"/api/items/{item.id}")).status_code == 200
    session.expire_all()
    [loan] = (await lending.list_loans(session, workspace_id))[0]
    assert (loan.item_id, loan.item_name, loan.borrower_name) == (None, "Drill", "bo") and loan.returned_at


async def test_deleting_an_account_takes_its_name_out_of_the_history(session, workspace_id, as_, people):
    item = await _drill(session, workspace_id)
    await as_("bo").post(f"/api/items/{item.id}/check-out")
    await account.delete_account(session, people["bo"])
    session.expire_all()
    [loan] = (await lending.list_loans(session, workspace_id, LoanStatus.open))[0]
    assert (loan.borrower_user_id, loan.borrower_name) == (None, lending.DELETED_ACCOUNT)


async def test_loans_stay_in_their_workspace(session, workspace_id, other_workspace_id, as_):
    item = await _drill(session, other_workspace_id)
    await items.check_out_item(session, other_workspace_id, item.id, Borrower(name="Sam"))
    [loan] = await lending.get_open_loans(session, other_workspace_id, item.id)
    mel = as_("mel")
    assert (await mel.get("/api/loans")).json()["total"] == 0
    assert (await mel.get(f"/api/loans?item_id={item.id}")).json()["total"] == 0
    assert (await mel.patch(f"/api/loans/{loan.id}", json={"due_on": None})).status_code == 404


# --- Members ---


async def test_plans_do_not_count_borrowers(session, workspace_id, people, monkeypatch):
    monkeypatch.setattr(config, "FREE_MAX_MEMBERS", 2)
    invite = await workspaces.create_invitation(session, workspace_id, people["olive"].id, "new@example.com", MembershipRole.borrower)
    joined = await workspaces.accept_invitation_as_new_user(session, invite.token, "correct horse", "New Person")
    membership = await workspaces.get_membership(session, joined.id, workspace_id)
    assert (membership.role, membership.name) == (MembershipRole.borrower, "New Person")
    with pytest.raises(EntitlementLimitError):
        await workspaces.create_invitation(session, workspace_id, people["olive"].id, "x@example.com")
    # Nor can the limit be dodged by joining first and being promoted after.
    with pytest.raises(EntitlementLimitError):
        await workspaces.update_member(session, workspace_id, joined.id, role=MembershipRole.member)


async def test_owner_changes_roles_but_not_the_last_owners(as_, people):
    olive = as_("olive")
    changed = await olive.patch(f"/api/members/{people['mel'].id}", json={"role": "borrower", "name": " Mel B "})
    assert (changed.json()["role"], changed.json()["name"]) == ("borrower", "Mel B")
    assert (await as_("mel").post("/api/items", json={"name": "x"})).status_code == 403
    demoted = await as_("olive").patch(f"/api/members/{people['olive'].id}", json={"role": "member"})
    assert demoted.status_code == 400
    assert (await as_("mel").patch(f"/api/members/{people['mel'].id}", json={"role": "owner"})).status_code == 403


async def test_invited_borrower_role_is_kept_in_the_database(session, workspace_id, people):
    await workspaces.create_invitation(session, workspace_id, people["olive"].id, "n@example.com", MembershipRole.borrower)
    session.expire_all()
    assert (await session.scalar(select(Invitation.role))) == MembershipRole.borrower


# --- A borrower's connected app ---


@pytest.fixture
def borrower_app(engine, workspace_id, people, monkeypatch):
    monkeypatch.setattr(mcp_server, "AsyncSessionLocal", async_sessionmaker(engine, expire_on_commit=False))
    ctx = mcp_server._MCPAuthContext(
        workspace_id=workspace_id,
        scope=mcp_server.MCPCredentialScope.read_write,
        user_id=people["bo"].id,
        is_borrower=True,
    )
    token = mcp_server._mcp_auth_ctx.set(ctx)
    yield
    mcp_server._mcp_auth_ctx.reset(token)


async def _refused(tool, **arguments):
    with pytest.raises(Exception) as exc:
        await mcp_server.mcp.call_tool(tool, arguments)
    return str(exc.value)


async def test_a_borrowers_app_can_only_borrow(session, workspace_id, borrower_app, people):
    item = await _drill(session, workspace_id)
    for tool, arguments in {
        "add_item": {"name": "x"},
        "update_item": {"item_id": item.id, "name": "x"},
        "move_item": {"item_id": item.id, "area": "x"},
        "remove_item": {"item_id": item.id},
        "bulk_import": {"items": [{"name": "x"}]},
    }.items():
        assert "only browse, check out and return" in await _refused(tool, **arguments), tool
    assert "for themselves" in await _refused("check_out_item", item_id=item.id, borrower="bea")

    out = await mcp_server.check_out_item(item_id=item.id)
    assert out["checked_out"]["loans"][0]["borrower"] == "bo" and out["checked_out"]["cost"] == 0
    assert "where it came from" in await _refused("check_in_item", item_id=item.id, area="Mine")
    assert (await mcp_server.check_in_item(item_id=item.id))["checked_in"]["checked_out"] is False

    await items.check_out_item(session, workspace_id, item.id, Borrower(name="bea", user_id=people["bea"].id))
    assert "Someone else has this" in await _refused("check_in_item", item_id=item.id)
    assert (await mcp_server.list_checked_out())["total"] == 0

    # Some of several, twice.
    bits = await _bits(session, workspace_id)
    await items.check_out_item(session, workspace_id, bits.id, Borrower(name="bea", user_id=people["bea"].id), quantity=1)
    for _ in range(2):
        out = await mcp_server.check_out_item(item_id=bits.id, quantity=2)
    assert out["checked_out"]["where"] == "Shop (5 of 10 checked out)" and out["checked_out"]["available"] == 5
    assert [loan["borrower"] for loan in out["checked_out"]["loans"]] == [None, "bo", "bo"]
    beas, first, second = [loan["id"] for loan in out["checked_out"]["loans"]]
    unclear = await _refused("check_in_item", item_id=bits.id)
    assert f"{first}, {second}" in unclear
    assert "Someone else" in await _refused("check_in_item", item_id=bits.id, loan_id=beas)
    back = await mcp_server.check_in_item(item_id=bits.id, loan_id=first, quantity=1)
    assert back["checked_in"]["available"] == 6
    seen = (await mcp_server.get_item(item_id=item.id))["item"]
    assert (seen["loans"][0]["borrower"], seen["serial_number"], seen["cost"]) == (None, None, 0)


async def test_an_app_follows_its_persons_role(session, workspace_id, people):
    from app.models import ConnectedApp, ConnectedAppToken
    from app.services import connected_apps

    connected = ConnectedApp(
        user_id=people["mel"].id, workspace_id=workspace_id, client_id="c", name="App", can_write=True,
        created_at=datetime.utcnow(), connected_at=datetime.utcnow(),
    )
    session.add(connected)
    await session.flush()
    session.add(ConnectedAppToken(
        app_id=connected.id, kind="access", token_hash=connected_apps._hash("bvat_x"),
        expires_at=datetime.utcnow() + timedelta(hours=1),
    ))
    await session.commit()
    assert (await mcp_server._credential_for(session, "bvat_x")).is_borrower is False
    await workspaces.update_member(session, workspace_id, people["mel"].id, role=MembershipRole.borrower)
    assert (await mcp_server._credential_for(session, "bvat_x")).is_borrower is True


async def test_an_agent_lends_to_someone(session, workspace_id, engine, monkeypatch):
    monkeypatch.setattr(mcp_server, "AsyncSessionLocal", async_sessionmaker(engine, expire_on_commit=False))
    monkeypatch.setenv("MCP_WORKSPACE_ID", str(workspace_id))
    item = await _drill(session, workspace_id)
    due = (_today() + timedelta(days=3)).isoformat()
    out = (await mcp_server.check_out_item(item_id=item.id, borrower="Sam", due=due))["checked_out"]
    assert (out["loans"][0]["borrower"], out["loans"][0]["due"], out["loans"][0]["overdue"]) == ("Sam", due, False)
    [listed] = (await mcp_server.list_checked_out())["items"]
    assert listed["loans"][0]["borrower"] == "Sam"
