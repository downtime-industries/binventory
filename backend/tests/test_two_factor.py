"""Two-factor sign-in, changing a password, and resetting one on the server."""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import reset_password
from app.auth import two_factor
from app.auth.oauth import create_session_token
from app.auth.throttle import MAX_PER_ACCOUNT_AND_IP, code_throttle, login_throttle
from app.database import get_session
from app.main import app
from app.services import security
from app.services.workspaces import register_user

EMAIL = "ann@example.com"
PASSWORD = "correct-horse-1"
NOW = 1_800_000_000


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    now = [NOW]
    monkeypatch.setattr(two_factor.time, "time", lambda: now[0])
    login_throttle._counts.clear()
    code_throttle._counts.clear()
    return now


@pytest.fixture
async def client(session):
    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
async def user(session):
    return await register_user(session, EMAIL, PASSWORD)


def _auth(token) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _code(secret, clock, steps=0) -> str:
    return two_factor.code_at(secret, clock[0] // 30 + steps)


async def _login(client, code="", password=PASSWORD):
    return await client.post("/api/auth/login", json={"email": EMAIL, "password": password, "code": code})


async def _turn_on(client, user, clock):
    auth = _auth(create_session_token(user))
    setup = (await client.post("/api/me/two-factor/setup", json={"password": PASSWORD}, headers=auth)).json()
    body = {"password": PASSWORD, "secret": setup["secret"], "code": _code(setup["secret"], clock)}
    response = await client.post("/api/me/two-factor", json=body, headers=auth)
    assert response.status_code == 200, response.text
    clock[0] += 30
    return setup["secret"], response.json()


def test_codes_match_the_rfc_6238_examples():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    for at, code in [(59, "287082"), (1111111109, "081804"), (2000000000, "279037"), (20000000000, "353130")]:
        assert two_factor.code_at(secret, at // 30) == code


async def test_turning_it_on_then_signing_in(client, user, clock):
    old = create_session_token(user)
    secret, on = await _turn_on(client, user, clock)

    assert (await client.get("/api/me", headers=_auth(old))).status_code == 401
    me = (await client.get("/api/me", headers=_auth(on["access_token"]))).json()
    assert (me["two_factor"], me["recovery_codes_left"]) == (True, 8)

    assert (await _login(client)).status_code == 403
    assert (await _login(client, "000000")).status_code == 401
    assert (await _login(client, password="wrong-password", code=_code(secret, clock))).status_code == 401
    good = await _login(client, _code(secret, clock))
    assert good.status_code == 200
    assert (await client.get("/api/me", headers=_auth(good.json()["access_token"]))).status_code == 200


async def test_setup_saves_nothing_until_a_code_comes_back(client, user, clock):
    auth = _auth(create_session_token(user))
    setup = (await client.post("/api/me/two-factor/setup", json={"password": PASSWORD}, headers=auth)).json()
    assert setup["qr"].startswith("data:image/svg+xml")
    bad = {"password": PASSWORD, "secret": setup["secret"], "code": _code(setup["secret"], clock, 5)}
    assert (await client.post("/api/me/two-factor", json=bad, headers=auth)).status_code == 400
    weak = {"password": PASSWORD, "secret": "", "code": _code("", clock)}
    assert (await client.post("/api/me/two-factor", json=weak, headers=auth)).status_code == 400
    assert (await _login(client)).status_code == 200


async def test_it_cant_be_replaced_while_on(client, user, clock):
    _, on = await _turn_on(client, user, clock)
    other = two_factor.new_secret()
    body = {"password": PASSWORD, "secret": other, "code": _code(other, clock)}
    assert (await client.post("/api/me/two-factor", json=body, headers=_auth(on["access_token"]))).status_code == 400


async def test_a_code_works_once_and_only_near_its_time(client, user, clock):
    secret, _ = await _turn_on(client, user, clock)
    assert (await _login(client, _code(secret, clock, -2))).status_code == 401
    assert (await _login(client, _code(secret, clock, 2))).status_code == 401
    code = _code(secret, clock)
    assert (await _login(client, f"{code[:3]} {code[3:]}")).status_code == 200
    assert (await _login(client, code)).status_code == 401
    clock[0] += 30
    assert (await _login(client, _code(secret, clock))).status_code == 200


@pytest.mark.parametrize("kind", ["app", "recovery"])
async def test_two_sign_ins_at_once_cant_share_a_code(client, engine, user, clock, kind):
    secret, on = await _turn_on(client, user, clock)
    code = _code(secret, clock) if kind == "app" else on["recovery_codes"][0]
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as one, factory() as two:
        users = [await s.get(type(user), user.id) for s in (one, two)]
        # Both have read the account, so neither sees that the other used it.
        results = [await security.use_code(s, u, code) for s, u in zip((one, two), users)]
    assert results == [True, False]


async def test_a_recovery_code_works_once(client, user, clock):
    _, on = await _turn_on(client, user, clock)
    code = on["recovery_codes"][3]
    response = await _login(client, code.upper().replace("-", " "))
    assert response.status_code == 200
    me = (await client.get("/api/me", headers=_auth(response.json()["access_token"]))).json()
    assert me["recovery_codes_left"] == 7
    assert (await _login(client, code)).status_code == 401


async def test_guessing_codes_is_limited_from_any_address(client, user, clock):
    secret, _ = await _turn_on(client, user, clock)
    for i in range(MAX_PER_ACCOUNT_AND_IP):
        body = {"email": EMAIL, "password": PASSWORD, "code": "000000"}
        headers = {"CF-Connecting-IP": f"8.8.{i}.1"}
        assert (await client.post("/api/auth/login", json=body, headers=headers)).status_code == 401
    assert (await _login(client, _code(secret, clock))).status_code == 429


async def test_wrong_passwords_dont_use_up_the_code_limit(client, user, clock):
    secret, _ = await _turn_on(client, user, clock)
    for _ in range(MAX_PER_ACCOUNT_AND_IP + 1):
        await _login(client, "000000", password="wrong-password")
    assert (await _login(client, _code(secret, clock))).status_code == 200


async def test_turning_it_off_takes_the_password_and_a_code(client, user, clock):
    secret, on = await _turn_on(client, user, clock)
    auth = _auth(on["access_token"])
    for password, code in [("wrong-password", _code(secret, clock)), (PASSWORD, "000000")]:
        body = {"password": password, "code": code}
        assert (await client.post("/api/me/two-factor/off", json=body, headers=auth)).status_code == 400
    body = {"password": PASSWORD, "code": _code(secret, clock)}
    off = await client.post("/api/me/two-factor/off", json=body, headers=auth)
    assert off.status_code == 200
    assert (await client.get("/api/me", headers=_auth(off.json()["access_token"]))).json()["two_factor"] is False
    assert (await _login(client)).status_code == 200


async def test_changing_the_password_signs_out_other_sessions(client, user):
    old = create_session_token(user)
    wrong = {"password": "wrong-password", "new_password": "battery-staple-2"}
    assert (await client.post("/api/me/password", json=wrong, headers=_auth(old))).status_code == 400
    short = {"password": PASSWORD, "new_password": "short"}
    assert (await client.post("/api/me/password", json=short, headers=_auth(old))).status_code == 400
    body = {"password": PASSWORD, "new_password": "battery-staple-2"}
    new = (await client.post("/api/me/password", json=body, headers=_auth(old))).json()["access_token"]
    assert (await client.get("/api/me", headers=_auth(old))).status_code == 401
    assert (await client.get("/api/me", headers=_auth(new))).status_code == 200
    assert (await _login(client)).status_code == 401
    assert (await _login(client, password="battery-staple-2")).status_code == 200


@pytest.mark.parametrize("path", ["password", "two-factor/setup", "two-factor", "two-factor/off"])
async def test_strangers_and_passwordless_accounts_are_refused(client, session, path):
    from app.services.workspaces import get_or_create_user

    body = {"password": "x", "new_password": "battery-staple-2", "secret": "x", "code": "x"}
    assert (await client.post(f"/api/me/{path}", json=body)).status_code in (401, 403)
    octocat = await get_or_create_user(session, "octocat")
    response = await client.post(f"/api/me/{path}", json=body, headers=_auth(create_session_token(octocat)))
    assert response.status_code == 400


def _run_reset(monkeypatch, *args, answers=("battery-staple-2", "battery-staple-2")):
    replies = iter(answers)
    monkeypatch.setattr(reset_password.getpass, "getpass", lambda prompt: next(replies))
    return asyncio.to_thread(reset_password.main, list(args))


@pytest.fixture
def server(engine, monkeypatch):
    async def ready():
        pass

    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    # The command runs its own event loop, so it can't share this one's connections.
    own = create_async_engine(engine.url, poolclass=NullPool)
    monkeypatch.setattr(reset_password, "init_db", ready)
    monkeypatch.setattr(reset_password.database, "AsyncSessionLocal", async_sessionmaker(own, expire_on_commit=False))


async def test_resetting_on_the_server_keeps_two_factor_unless_told(
    client, session, user, clock, server, monkeypatch, capsys
):
    secret, on = await _turn_on(client, user, clock)

    assert await _run_reset(monkeypatch, EMAIL.upper()) == 0
    assert "still on" in capsys.readouterr().out
    session.expire_all()
    assert (await client.get("/api/me", headers=_auth(on["access_token"]))).status_code == 401
    assert (await _login(client, password="battery-staple-2")).status_code == 403
    assert (await _login(client, _code(secret, clock), password="battery-staple-2")).status_code == 200

    assert await _run_reset(monkeypatch, EMAIL, "--turn-off-two-factor") == 0
    session.expire_all()
    assert (await _login(client, password="battery-staple-2")).status_code == 200


async def test_resetting_refuses_what_it_cant_do(client, user, server, monkeypatch):
    assert await _run_reset(monkeypatch, "nobody@example.com") == 1
    assert await _run_reset(monkeypatch, EMAIL, answers=("battery-staple-2", "different-3")) == 1
    assert await _run_reset(monkeypatch, EMAIL, answers=("short", "short")) == 1
    assert (await _login(client)).status_code == 200
