import getpass
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import create_admin
from app.auth import oauth
from app.auth.oauth import create_access_token
from app.core import config
from app.database import get_session
from app.main import app
from app.models import (
    AgentEvent,
    Attachment,
    Entitlements,
    Item,
    MCPCredential,
    Membership,
    MembershipRole,
    User,
    Workspace,
    WorkspaceClaim,
)
from app.routes import admin_router
from app.services import workspaces as workspace_service

ADMIN = "admin@example.com"
PASSWORD = "correct-horse-1"
ROUTES = [(method, f"/api{route.path}") for route in admin_router.routes for method in sorted(route.methods)]
BACKEND_DIR = Path(__file__).resolve().parents[1]
MISSING = {"detail": "Not Found"}


@pytest.fixture
async def client(session, monkeypatch):
    async def override_get_session():
        yield session

    monkeypatch.setattr(config, "ADMIN_EMAILS", frozenset({ADMIN}))
    app.dependency_overrides[get_session] = override_get_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


def _auth(username: str) -> dict:
    return {"Authorization": f"Bearer {create_access_token({'sub': username})}"}


@pytest.fixture
async def admin(session) -> dict:
    await workspace_service.register_user(session, ADMIN, PASSWORD, allow_admin=True)
    return _auth(ADMIN)


async def _user_count(session) -> int:
    return (await session.execute(select(func.count()).select_from(User))).scalar_one()


def test_every_admin_route_is_read_only():
    assert len(ROUTES) >= 3
    assert {method for method, _ in ROUTES} == {"GET"}


@pytest.mark.parametrize("method,path", ROUTES)
async def test_admin_routes_open_only_for_the_admin(client, session, admin, monkeypatch, method, path):
    monkeypatch.setattr(oauth, "API_TOKEN", "machine-secret")
    owner = await workspace_service.register_user(session, "owner@example.com", PASSWORD)
    session.add(User(username="githubber"))
    await session.commit()
    before = await _user_count(session)

    refused = {
        "anonymous": {},
        "bad token": {"Authorization": "Bearer nonsense"},
        "workspace owner": _auth(owner.username),
        "github user": _auth("githubber"),
        "unknown user": _auth("never-seen"),
        "api token": {"Authorization": "Bearer machine-secret"},
    }
    for who, headers in refused.items():
        resp = await client.request(method, path, headers=headers)
        assert (resp.status_code, resp.json()) == (404, MISSING), who
        # Bad parameters mustn't give the route away either.
        resp = await client.request(method, path, headers=headers, params={"skip": "x", "limit": "x"})
        assert (resp.status_code, resp.json()) == (404, MISSING), who
    assert await _user_count(session) == before

    assert (await client.request(method, path, headers=admin)).status_code == 200


async def test_refusal_matches_a_route_that_does_not_exist(client):
    refused = await client.get("/api/admin/overview")
    missing = await client.get("/api/admin/no-such-thing")
    assert (refused.status_code, refused.json()) == (missing.status_code, missing.json())
    assert set(refused.headers) == set(missing.headers)
    assert "/admin" not in (await client.get("/openapi.json")).text


def test_refusal_looks_the_same_when_the_app_serves_the_frontend(tmp_path):
    """main.py decides whether to serve the frontend on import, so this needs
    its own process."""
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<p>the app</p>")
    script = (
        "from fastapi.testclient import TestClient; from app.main import app; c = TestClient(app); "
        "a, b = c.get('/api/admin/overview'), c.get('/api/nothing'); "
        "assert a.status_code == b.status_code == 404 and a.content == b.content; "
        "a, b = c.post('/api/admin/overview'), c.post('/api/nothing'); "
        "assert a.status_code == b.status_code and a.content == b.content and a.headers == b.headers; "
        "assert 'the app' in c.get('/admin').text"
    )
    env = {**os.environ, "DATA_DIR": str(tmp_path), "STATIC_FILES_DIR": str(tmp_path), "ADMIN_EMAILS": ADMIN}
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("path", [path for _, path in ROUTES])
async def test_nobody_is_admin_when_admin_emails_is_empty(client, admin, monkeypatch, path):
    monkeypatch.setattr(config, "ADMIN_EMAILS", frozenset())
    assert (await client.get(path, headers=admin)).status_code == 404


async def test_api_token_is_refused_even_with_an_admin_email(client, session, monkeypatch):
    monkeypatch.setattr(oauth, "API_TOKEN", "machine-secret")
    session.add(User(username="api-token", email=ADMIN))
    await session.commit()
    resp = await client.get("/api/admin/overview", headers={"Authorization": "Bearer machine-secret"})
    assert resp.status_code == 404


async def test_a_username_never_matches(client, session, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_EMAILS", frozenset({ADMIN, "octocat"}))
    session.add_all([User(username="octocat"), User(username=ADMIN)])
    await session.commit()
    for username in ("octocat", ADMIN):
        assert (await client.get("/api/admin/overview", headers=_auth(username))).status_code == 404


async def test_stored_email_matches_whatever_its_case(client, session):
    session.add(User(username="someone", email="Admin@Example.COM"))
    await session.commit()
    assert (await client.get("/api/admin/overview", headers=_auth("someone"))).status_code == 200


async def test_me(client, session, admin):
    await workspace_service.register_user(session, "bob@example.com", PASSWORD)
    assert (await client.get("/api/me")).status_code == 401
    assert (await client.get("/api/me", headers=admin)).json() == {
        "username": ADMIN,
        "email": ADMIN,
        "is_admin": True,
        "has_password": True,
        "two_factor": False,
        "recovery_codes_left": 0,
    }
    assert (await client.get("/api/me", headers=_auth("bob@example.com"))).json()["is_admin"] is False


# --- Squatting ---


@pytest.mark.parametrize("email", [ADMIN, "  ADMIN@Example.com "])
async def test_admin_address_cannot_be_registered(client, session, email):
    resp = await client.post("/api/auth/register", json={"email": email, "password": PASSWORD})
    assert resp.status_code == 400
    assert await _user_count(session) == 0

    # Word for word what an ordinary taken address gets.
    await client.post("/api/auth/register", json={"email": "bob@example.com", "password": PASSWORD})
    taken = await client.post("/api/auth/register", json={"email": "bob@example.com", "password": PASSWORD})
    assert resp.json() == taken.json()


async def test_admin_address_cannot_be_claimed_by_invitation(client, session):
    owner = await workspace_service.register_user(session, "owner@example.com", PASSWORD)
    invite = await client.post("/api/invitations", headers=_auth(owner.username), json={"email": "Admin@example.com"})
    url = f"/api/invitations/{invite.json()['token']}"
    assert (await client.get(url)).json()["account_exists"] is True

    resp = await client.post(f"{url}/accept", json={"password": PASSWORD})
    assert resp.status_code == 400
    assert "already exists" in resp.json()["detail"]
    assert await _user_count(session) == 1


async def test_existing_admin_account_logs_in_and_accepts_invitations(client, session, admin):
    owner = await workspace_service.register_user(session, "owner@example.com", PASSWORD)
    login = await client.post("/api/auth/login", json={"email": ADMIN, "password": PASSWORD})
    assert login.status_code == 200
    invite = await client.post("/api/invitations", headers=_auth(owner.username), json={"email": ADMIN})
    accepted = await client.post(f"/api/invitations/{invite.json()['token']}/accept", headers=admin, json={})
    assert accepted.status_code == 200


def test_create_admin_command(tmp_path):
    """Runs against its own migrated SQLite file, as the command does for real."""
    script = (
        "import getpass, sys; from app import create_admin; "
        "getpass.getpass = lambda prompt: 'correct-horse-1'; "
        "sys.exit(create_admin.main([sys.argv[1]]))"
    )
    env = {
        **os.environ,
        "DATA_DIR": str(tmp_path),
        "DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path}/admin.db",
        "ADMIN_EMAILS": ADMIN,
    }

    def run(email):
        return subprocess.run(
            [sys.executable, "-c", script, email],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )

    created = run("Admin@Example.com")
    assert created.returncode == 0, created.stderr
    again = run(ADMIN)
    assert again.returncode == 1 and "already exists" in again.stderr
    stranger = run("bob@example.com")
    assert stranger.returncode == 1 and "ADMIN_EMAILS" in stranger.stderr


def test_create_admin_rejects_mismatched_passwords(monkeypatch, capsys):
    monkeypatch.setattr(config, "ADMIN_EMAILS", frozenset({ADMIN}))
    answers = iter(["correct-horse-1", "something-else"])
    monkeypatch.setattr(getpass, "getpass", lambda prompt: next(answers))
    assert create_admin.main([ADMIN]) == 1
    assert "match" in capsys.readouterr().err


# --- Figures ---


@pytest.fixture
async def site(session, admin):
    """The admin's own workspace, a busy one, one waiting to be claimed and
    one that was claimed."""
    now = datetime.utcnow()
    long_ago = now - timedelta(days=60)
    bob = await workspace_service.register_user(session, "bob@example.com", PASSWORD)
    carol = User(username="carol-gh", created_at=long_ago)
    busy, waiting, claimed = (
        Workspace(name="Busy 100%", created_at=long_ago),
        Workspace(name="Waiting", created_at=now - timedelta(days=2)),
        Workspace(name="Claimed", created_at=now - timedelta(days=10)),
    )
    session.add_all([carol, busy, waiting, claimed])
    await session.flush()
    session.add_all(
        [
            Membership(user_id=carol.id, workspace_id=busy.id, role=MembershipRole.owner),
            Membership(user_id=bob.id, workspace_id=busy.id, role=MembershipRole.member),
            Membership(user_id=bob.id, workspace_id=claimed.id, role=MembershipRole.owner),
            Entitlements(workspace_id=busy.id, plan_name="household"),
            MCPCredential(workspace_id=busy.id, name="SecretCred", token_hash="h", token_prefix="bvmcp_secret"),
            WorkspaceClaim(
                workspace_id=waiting.id,
                nonce="secret-nonce",
                client_name="claude",
                created_at=now - timedelta(days=2),
                expires_at=now + timedelta(days=5),
            ),
            WorkspaceClaim(
                workspace_id=claimed.id,
                nonce="secret-nonce-2",
                client_name="cursor",
                created_at=now - timedelta(days=10),
                expires_at=now - timedelta(days=3),
                claimed_at=now - timedelta(days=5),
            ),
        ]
    )
    items = [
        Item(workspace_id=busy.id, name=f"Private thing {n}", created_at=day, updated_at=day)
        for n, day in enumerate([long_ago, now - timedelta(days=3), now - timedelta(days=3)])
    ]
    session.add_all(items)
    await session.flush()
    session.add(
        Attachment(
            workspace_id=busy.id,
            item_id=items[0].id,
            storage_key="private/key",
            thumbnail_storage_key="private/thumb",
            content_type="image/jpeg",
            size_bytes=5000,
            width=1,
            height=1,
            created_at=now - timedelta(days=1),
        )
    )
    for kind, workspace_id, client_name, age in [
        ("keyless_start", waiting.id, "claude", 2),
        ("keyless_start", 901, "claude", 20),
        ("expired", 901, "claude", 13),
        ("keyless_start", claimed.id, "cursor", 10),
        ("claim", claimed.id, "cursor", 5),
        ("keyless_start", 902, None, 45),
        ("expired", 902, None, 38),
    ]:
        session.add(
            AgentEvent(
                kind=kind, workspace_id=workspace_id, client_name=client_name, created_at=now - timedelta(days=age)
            )
        )
    session.add(User(username="api-token"))
    await session.commit()
    return {"busy": busy.id, "waiting": waiting.id, "claimed": claimed.id, "now": now}


async def test_overview_numbers(client, admin, site):
    data = (await client.get("/api/admin/overview", headers=admin)).json()
    assert (data["user_count"], data["workspace_count"], data["item_count"]) == (3, 5, 3)
    assert data["storage_bytes"] == 5000

    days = {day["date"]: day for day in data["days"]}
    assert len(data["days"]) == 30
    assert sum(day["signups"] for day in data["days"]) == 2

    def day(age):
        return days[str((site["now"] - timedelta(days=age)).date())]

    assert day(0)["signups"] == 2
    # Two items in one workspace on the same day are one active workspace.
    assert day(3)["active_workspaces"] == 1
    assert day(1)["active_workspaces"] == 1
    assert day(2)["active_workspaces"] == 0

    assert data["agent_periods"] == [
        {"days": 7, "keyless_starts": 1, "claims": 1, "expired": 0, "claim_rate": 0.0},
        {"days": 30, "keyless_starts": 3, "claims": 1, "expired": 1, "claim_rate": pytest.approx(1 / 3)},
    ]
    assert data["unclaimed_count"] == 1
    assert data["agent_clients"] == [
        {"name": "claude", "keyless_starts": 2},
        {"name": "cursor", "keyless_starts": 1},
    ]


async def test_overview_of_an_empty_site(client, admin):
    data = (await client.get("/api/admin/overview", headers=admin)).json()
    assert data["storage_bytes"] == 0
    assert data["agent_periods"][0]["claim_rate"] is None


async def test_users_list(client, admin, site):
    data = (await client.get("/api/admin/users", headers=admin)).json()
    assert data["total"] == 3
    by_name = {user["username"]: user for user in data["users"]}
    assert by_name["bob@example.com"]["workspace_count"] == 3
    assert by_name["bob@example.com"]["sign_in"] == "password"
    assert by_name["carol-gh"]["sign_in"] == "github"

    async def names(**params):
        resp = (await client.get("/api/admin/users", headers=admin, params=params)).json()
        return [user["username"] for user in resp["users"]], resp["total"]

    assert await names(search="BOB") == (["bob@example.com"], 1)
    assert await names(search="%") == ([], 0)
    everyone, _ = await names()
    assert await names(skip=1, limit=1) == ([everyone[1]], 3)


async def test_workspaces_list(client, admin, site):
    data = (await client.get("/api/admin/workspaces", headers=admin)).json()
    assert data["total"] == 5
    by_id = {workspace["id"]: workspace for workspace in data["workspaces"]}

    busy = by_id[site["busy"]]
    assert busy["owner"] == "carol-gh"
    assert (busy["member_count"], busy["item_count"], busy["storage_bytes"]) == (2, 3, 5000)
    assert busy["plan_name"] == "household"
    assert datetime.fromisoformat(busy["last_activity_at"]).date() == (site["now"] - timedelta(days=1)).date()
    assert (busy["unclaimed"], busy["expires_at"]) == (False, None)

    waiting = by_id[site["waiting"]]
    assert (waiting["owner"], waiting["member_count"], waiting["unclaimed"]) == (None, 0, True)
    assert waiting["expires_at"] is not None
    assert waiting["plan_name"] == "self-hosted"
    assert by_id[site["claimed"]]["unclaimed"] is False

    async def ids(search):
        resp = await client.get("/api/admin/workspaces", headers=admin, params={"search": search})
        return [workspace["id"] for workspace in resp.json()["workspaces"]]

    assert await ids("100%") == [site["busy"]]
    assert await ids("carol") == [site["busy"]]
    assert await ids("nothing like this") == []


async def test_query_count_does_not_grow_with_rows(client, admin, site, session, engine):
    statements = []

    def count(*args):
        statements.append(args[2])

    async def queries(path):
        statements.clear()
        assert (await client.get(path, headers=admin)).status_code == 200
        return len(statements)

    paths = [path for _, path in ROUTES]
    event.listen(engine.sync_engine, "before_cursor_execute", count)
    before = [await queries(path) for path in paths]
    async with async_sessionmaker(engine)() as other:
        for n in range(15):
            await workspace_service.register_user(other, f"extra{n}@example.com", PASSWORD)
    after = [await queries(path) for path in paths]
    event.remove(engine.sync_engine, "before_cursor_execute", count)
    assert after == before


@pytest.mark.parametrize("path", [path for _, path in ROUTES])
async def test_no_private_data_in_responses(client, admin, site, path):
    resp = await client.get(path, headers=admin)

    def keys(value):
        if isinstance(value, dict):
            for key, inner in value.items():
                yield key
                yield from keys(inner)
        elif isinstance(value, list):
            for inner in value:
                yield from keys(inner)

    banned = ("token", "hash", "password", "prefix", "nonce", "secret", "url", "link", "key_", "photo", "items")
    assert not [key for key in keys(resp.json()) if any(word in key for word in banned)]
    for private in ("Private thing", "private/", "secret", "SecretCred", "argon2", "/claim/"):
        assert private not in resp.text
