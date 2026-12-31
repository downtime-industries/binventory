"""Deleting an account: what goes, what stays, and what stops it."""

import asyncio

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import oauth
from app.auth.oauth import create_access_token, create_session_token
from app.auth.throttle import MAX_PER_ACCOUNT_AND_IP, login_throttle
from app.core import config
from app.database import get_session
from app.main import app
from app.models import (
    Attachment,
    Base,
    Entitlements,
    Invitation,
    Item,
    Location,
    LocationType,
    Membership,
    MembershipRole,
    User,
    Workspace,
)
from app.services import account, attachments, billing, items, locations
from app.services.workspaces import register_user
from app.storage.local import LocalStorageBackend

PASSWORD = "correct-horse-1"


@pytest.fixture(autouse=True)
def storage(tmp_path, monkeypatch):
    backend = LocalStorageBackend(tmp_path / "files")
    monkeypatch.setattr(attachments, "get_storage_backend", lambda: backend)
    monkeypatch.setattr(config, "BILLING_HANDOFF_SECRET", None)
    login_throttle._counts.clear()
    return backend


@pytest.fixture
async def client(session):
    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _person(session, email) -> tuple[User, int]:
    user = await register_user(session, email, PASSWORD)
    return user, await session.scalar(select(Membership.workspace_id).where(Membership.user_id == user.id))


def _auth(user) -> dict:
    return {"Authorization": f"Bearer {create_session_token(user)}"}


async def _delete(client, user, **body):
    return await client.post("/api/me/delete", json=body or {"password": PASSWORD}, headers=_auth(user))


async def _photo(session, storage, workspace_id, n, **owner) -> list[str]:
    keys = [f"workspaces/{workspace_id}/attachments/{n}.jpg", f"workspaces/{workspace_id}/attachments/{n}t.jpg"]
    for key in keys:
        await storage.put(key, b"x", "image/jpeg")
    session.add(
        Attachment(
            workspace_id=workspace_id, storage_key=keys[0], thumbnail_storage_key=keys[1],
            content_type="image/jpeg", size_bytes=1, width=1, height=1, **owner,
        )
    )
    await session.commit()
    return keys


def _files(storage) -> set[str]:
    return {str(p.relative_to(storage.base_dir)) for p in storage.base_dir.rglob("*") if p.is_file()}


async def test_everything_of_theirs_goes_and_nothing_of_anyone_elses(client, session, storage):
    ana, mine = await _person(session, "ana@example.com")
    ben, his = await _person(session, "ben@example.com")
    for workspace_id in (mine, his):
        item = Item(workspace_id=workspace_id, name="Drill")
        session.add(item)
        await session.flush()
        await _photo(session, storage, workspace_id, 1, item_id=item.id)
    # Left behind by an item deleted earlier.
    await storage.put(f"workspaces/{mine}/attachments/stray.jpg", b"x", "image/jpeg")
    # Its number starts with theirs.
    await storage.put(f"workspaces/{mine}0/attachments/a.jpg", b"x", "image/jpeg")
    token = await client.post("/api/mcp-credentials", json={"name": "a", "scope": "read_write"}, headers=_auth(ana))
    assert token.status_code == 200

    preview = (await client.get("/api/me/deletion", headers=_auth(ana))).json()
    assert preview == {
        "deleted": [{"name": "ana@example.com's Workspace", "item_count": 1, "paid_plan": None}], "left": [], "blocked": []
    }
    assert (await _delete(client, ana)).status_code == 200

    assert (await session.scalars(select(User.email))).all() == ["ben@example.com"]
    for table in Base.metadata.sorted_tables:
        for name in ("workspace_id", "user_id"):
            if name in table.c and table.name != "agent_events":
                gone = mine if name == "workspace_id" else ana.id
                count = await session.scalar(select(func.count()).select_from(table).where(table.c[name] == gone))
                assert count == 0, table.name
    assert (await session.scalars(select(Item.workspace_id))).all() == [his]
    assert _files(storage) == {
        f"workspaces/{his}/attachments/1.jpg", f"workspaces/{his}/attachments/1t.jpg", f"workspaces/{mine}0/attachments/a.jpg"
    }


async def test_an_old_sign_in_does_not_bring_the_account_back(client, session):
    ana, _ = await _person(session, "ana@example.com")
    old = _auth(ana)
    assert (await _delete(client, ana)).status_code == 200
    for path in ("/api/me", "/api/workspaces", "/api/items"):
        assert (await client.get(path, headers=old)).status_code == 401
    assert await session.scalar(select(func.count()).select_from(User)) == 0

    # Someone else may register the address: nobody checks who owns it.
    session.expunge_all()
    again, _ = await _person(session, "ana@example.com")
    assert (await client.get("/api/items", headers=old)).status_code == 401
    assert (await client.get("/api/items", headers=_auth(again))).status_code == 200


async def test_sign_ins_from_before_the_update_still_work(client, session):
    await _person(session, "ana@example.com")
    old = {"Authorization": f"Bearer {create_access_token({'sub': 'ana@example.com'})}"}
    assert (await client.get("/api/items", headers=old)).status_code == 200


async def test_a_shared_workspace_stays(client, session):
    ana, mine = await _person(session, "ana@example.com")
    ben, his = await _person(session, "ben@example.com")
    session.add(Membership(user_id=ana.id, workspace_id=his, role=MembershipRole.member))
    session.add(Item(workspace_id=his, name="Drill"))
    await session.commit()
    preview = (await client.get("/api/me/deletion", headers=_auth(ana))).json()
    assert preview["left"] == ["ben@example.com's Workspace"]
    assert (await _delete(client, ana)).status_code == 200
    assert (await session.scalars(select(Workspace.id))).all() == [his]
    assert (await session.scalars(select(Membership.user_id))).all() == [ben.id]
    assert (await session.scalars(select(Item.name))).all() == ["Drill"]


async def test_the_only_owner_of_a_shared_workspace_is_stopped(client, session, storage):
    ana, mine = await _person(session, "ana@example.com")
    ben, _ = await _person(session, "ben@example.com")
    session.add(Membership(user_id=ben.id, workspace_id=mine, role=MembershipRole.member))
    await session.commit()
    await storage.put(f"workspaces/{mine}/attachments/a.jpg", b"x", "image/jpeg")
    preview = (await client.get("/api/me/deletion", headers=_auth(ana))).json()
    assert preview["blocked"] == ["ana@example.com's Workspace"]
    headers, ben_id = _auth(ana), ben.id
    resp = await client.post("/api/me/delete", json={"password": PASSWORD}, headers=headers)
    assert resp.status_code == 409 and "only owner" in resp.json()["detail"]
    assert await session.scalar(select(func.count()).select_from(User)) == 2
    assert _files(storage)

    # Once the other person is out, it goes through.
    assert (await client.delete(f"/api/members/{ben_id}", headers=headers)).status_code == 200
    assert (await client.post("/api/me/delete", json={"password": PASSWORD}, headers=headers)).status_code == 200


async def test_nobody_can_join_a_workspace_while_it_is_being_deleted(engine, session, monkeypatch):
    ana, mine = await _person(session, "ana@example.com")
    ben, _ = await _person(session, "ben@example.com")
    ben_id = ben.id

    async def join():
        async with AsyncSession(engine) as other:
            other.add(Membership(user_id=ben_id, workspace_id=mine, role=MembershipRole.member))
            await other.commit()

    joining = []

    async def cancel_plans(workspace_ids):
        joining.append(asyncio.create_task(join()))
        await asyncio.sleep(0.3)
        assert not joining[0].done()

    monkeypatch.setattr(billing, "cancel_plans", cancel_plans)
    await account.delete_account(session, ana)
    with pytest.raises(IntegrityError):
        await joining[0]
    assert mine not in (await session.scalars(select(Workspace.id))).all()


async def test_invitations_to_their_address_go(client, session):
    ana, _ = await _person(session, "ana@example.com")
    ben, _ = await _person(session, "ben@example.com")
    for email in ("ana@example.com", "cy@example.com"):
        assert (await client.post("/api/invitations", json={"email": email}, headers=_auth(ben))).status_code == 200
    assert (await _delete(client, ana)).status_code == 200
    assert (await session.scalars(select(Invitation.email))).all() == ["cy@example.com"]


async def test_the_password_is_needed_and_cannot_be_guessed_at(client, session):
    ana, _ = await _person(session, "ana@example.com")
    away = {**_auth(ana), "cf-connecting-ip": "8.8.8.8"}
    for body in ({}, {"password": "wrong"}, {"username": "ana@example.com"}):
        resp = await client.post("/api/me/delete", json=body, headers=away)
        assert resp.status_code == 400
    for _ in range(MAX_PER_ACCOUNT_AND_IP - 3):
        await client.post("/api/me/delete", json={"password": "wrong"}, headers=away)
    resp = await client.post("/api/me/delete", json={"password": PASSWORD}, headers=away)
    assert resp.status_code == 429
    assert await session.scalar(select(func.count()).select_from(User)) == 1


async def test_a_github_account_confirms_with_its_username(client, session):
    user = User(username="octocat")
    session.add(user)
    await session.commit()
    assert (await client.get("/api/me", headers=_auth(user))).json()["has_password"] is False
    assert (await _delete(client, user, username="octodog")).status_code == 400
    assert (await _delete(client, user, username="octocat")).status_code == 200


async def test_signed_out_and_machine_callers_are_refused(client, session, monkeypatch):
    assert (await client.post("/api/me/delete", json={"password": PASSWORD})).status_code == 401
    monkeypatch.setattr(oauth, "API_TOKEN", "machine")
    resp = await client.post("/api/me/delete", json={"username": "api-token"}, headers={"Authorization": "Bearer machine"})
    assert resp.status_code == 403


# --- Plans ---


@pytest.fixture
def billing_site(monkeypatch):
    """Stands in for the billing site. Set .reply to change its answer."""

    class Site:
        reply = httpx.Response(200, json={"closed": True})
        asked: list[httpx.Request] = []

    site = Site()
    site.asked = []

    def answer(request):
        site.asked.append(request)
        if isinstance(site.reply, Exception):
            raise site.reply
        return httpx.Response(site.reply.status_code, content=site.reply.content)

    real = httpx.AsyncClient
    monkeypatch.setattr(billing.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer), **kw))
    monkeypatch.setattr(config, "BILLING_HANDOFF_SECRET", "s3cret")
    monkeypatch.setattr("app.auth.billing_handoff.BILLING_HANDOFF_SECRET", "s3cret")
    monkeypatch.setattr(config, "BILLING_INTERNAL_URL", "http://billing:8100")
    return site


async def _paying(session, email="ana@example.com"):
    user, workspace_id = await _person(session, email)
    session.add(Entitlements(workspace_id=workspace_id, plan_name="basic", mcp_enabled=True))
    await session.commit()
    return user, workspace_id


async def test_a_paid_plan_is_cancelled_first(client, session, billing_site):
    ana, _ = await _paying(session)
    preview = (await client.get("/api/me/deletion", headers=_auth(ana))).json()
    assert preview["deleted"][0]["paid_plan"] == "basic"
    assert (await _delete(client, ana)).status_code == 200
    assert [str(r.url) for r in billing_site.asked] == ["http://billing:8100/billing/close"]


@pytest.mark.parametrize(
    "reply",
    [
        httpx.ConnectError("down"),
        httpx.Response(502),
        httpx.Response(401, json={}),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"closed": False}),
    ],
)
async def test_nothing_goes_if_the_plan_cannot_be_cancelled(client, session, storage, billing_site, reply):
    ana, mine = await _paying(session)
    await storage.put(f"workspaces/{mine}/attachments/a.jpg", b"x", "image/jpeg")
    headers = _auth(ana)
    billing_site.reply = reply
    resp = await client.post("/api/me/delete", json={"password": PASSWORD}, headers=headers)
    assert resp.status_code == 503 and "nothing was deleted" in resp.json()["detail"]
    assert _files(storage)
    assert (await client.get("/api/items", headers=headers)).status_code == 200

    billing_site.reply = httpx.Response(200, json={"closed": True})
    assert (await client.post("/api/me/delete", json={"password": PASSWORD}, headers=headers)).status_code == 200


async def test_an_unset_billing_address_stops_it(client, session, monkeypatch):
    monkeypatch.setattr(config, "BILLING_HANDOFF_SECRET", "s3cret")
    monkeypatch.setattr("app.auth.billing_handoff.BILLING_HANDOFF_SECRET", "s3cret")
    monkeypatch.setattr(config, "BILLING_INTERNAL_URL", "")
    ana, _ = await _paying(session)
    assert (await _delete(client, ana)).status_code == 503


async def test_the_account_stays_if_photos_cannot_be_deleted(client, session, storage, monkeypatch):
    ana, _ = await _person(session, "ana@example.com")
    headers = _auth(ana)

    async def broken(prefix):
        raise OSError("disk")

    monkeypatch.setattr(storage, "delete_prefix", broken)
    assert (await client.post("/api/me/delete", json={"password": PASSWORD}, headers=headers)).status_code == 503
    assert (await client.get("/api/items", headers=headers)).status_code == 200


# --- Photos ---


async def test_deleting_an_item_or_place_deletes_its_photos(session, storage, workspace_id):
    area = Location(workspace_id=workspace_id, name="Garage", type=LocationType.area)
    session.add(area)
    await session.flush()
    box = Location(workspace_id=workspace_id, name="Box", type=LocationType.container, parent_id=area.id)
    item = Item(workspace_id=workspace_id, name="Drill")
    kept = Item(workspace_id=workspace_id, name="Saw")
    session.add_all([box, item, kept])
    await session.flush()
    kept.location_id = box.id
    await _photo(session, storage, workspace_id, 1, location_id=area.id)
    await _photo(session, storage, workspace_id, 2, location_id=box.id)
    await _photo(session, storage, workspace_id, 3, item_id=item.id)
    stays = await _photo(session, storage, workspace_id, 4, item_id=kept.id)
    assert await items.delete_item(session, workspace_id, item.id)
    assert await locations.delete_location(session, workspace_id, area.id)
    assert _files(storage) == set(stays)


async def test_deleting_by_prefix_needs_a_whole_folder(storage):
    for prefix in ("", "/", "./", "workspaces/1", "../"):
        with pytest.raises(ValueError):
            await storage.delete_prefix(prefix)
    await storage.delete_prefix("workspaces/404/")


async def test_deleting_by_prefix_on_each_kind_of_storage(storage_backend):
    for key in ("workspaces/901/attachments/a.jpg", "workspaces/901/b.jpg", "workspaces/9012/a.jpg"):
        await storage_backend.put(key, b"x", "image/jpeg")
    await storage_backend.delete_prefix("workspaces/901/")
    assert await storage_backend.get("workspaces/9012/a.jpg") == b"x"
    for key in ("workspaces/901/attachments/a.jpg", "workspaces/901/b.jpg"):
        with pytest.raises(FileNotFoundError):
            await storage_backend.get(key)
    with pytest.raises(ValueError):
        await storage_backend.delete_prefix("workspaces/901")
