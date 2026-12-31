import pytest
from starlette.requests import Request

from app.auth import throttle
from app.auth.throttle import LoginThrottle, client_ip
from app.services import workspaces as workspace_service

from .test_admin import PASSWORD, client  # noqa: F401


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def limiter(clock):
    return LoginThrottle(clock)


def _tries(limiter, email, ip, count):
    return [limiter.attempt(email, ip) for _ in range(count)]


def test_limits_one_account_from_one_address(limiter, clock):
    limit = throttle.MAX_PER_ACCOUNT_AND_IP
    assert all(_tries(limiter, "a@example.com", "1.1.1.1", limit))
    assert not limiter.attempt(" A@example.com", "1.1.1.1")
    # The owner, elsewhere, isn't locked out.
    assert limiter.attempt("a@example.com", "2.2.2.2")

    clock.now += throttle.WINDOW_SECONDS
    assert limiter.attempt("a@example.com", "1.1.1.1")


def test_refused_attempts_do_not_extend_the_wait(limiter, clock):
    _tries(limiter, "a@example.com", "1.1.1.1", throttle.MAX_PER_ACCOUNT_AND_IP)
    clock.now += throttle.WINDOW_SECONDS - 1
    assert not limiter.attempt("a@example.com", "1.1.1.1")
    clock.now += 1
    assert limiter.attempt("a@example.com", "1.1.1.1")


def test_limits_one_address_across_accounts(limiter):
    for n in range(throttle.MAX_PER_IP):
        assert limiter.attempt(f"{n}@example.com", "1.1.1.1")
    assert not limiter.attempt("another@example.com", "1.1.1.1")


def test_success_clears_the_account_but_not_other_failures(limiter):
    _tries(limiter, "a@example.com", "1.1.1.1", throttle.MAX_PER_ACCOUNT_AND_IP)
    limiter.succeeded("a@example.com", "1.1.1.1")
    assert limiter.attempt("a@example.com", "1.1.1.1")
    assert limiter._count(("1.1.1.1",)) == throttle.MAX_PER_ACCOUNT_AND_IP


def test_memory_is_bounded(limiter, monkeypatch):
    monkeypatch.setattr(throttle, "MAX_KEYS", 20)
    for n in range(200):
        limiter.attempt("a" * 10_000, f"1.1.{n}.1")
    assert len(limiter._counts) == 20
    assert max(len(part) for key in limiter._counts for part in key) <= 254


@pytest.mark.parametrize(
    "peer,header,expected",
    [
        ("172.18.0.3", "8.8.8.8", "8.8.8.8"),
        ("8.8.4.4", None, "8.8.4.4"),
        ("::ffff:8.8.4.4", None, "8.8.4.4"),
        ("172.18.0.3", None, None),
        ("172.18.0.3", "x" * 5000, None),
        ("172.18.0.3", "2606:4700:1:2:3::4", "2606:4700:1:2::/64"),
    ],
)
def test_client_ip(peer, header, expected):
    headers = [(b"cf-connecting-ip", header.encode())] if header else []
    assert client_ip(Request({"type": "http", "headers": headers, "client": (peer, 1)})) == expected


async def test_login_route_refuses_after_too_many_failures(client, session, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.routes.auth.login_throttle", LoginThrottle())
    await workspace_service.register_user(session, "bob@example.com", PASSWORD)

    async def login(password, ip):
        return await client.post(
            "/api/auth/login",
            json={"email": "bob@example.com", "password": password},
            headers={"CF-Connecting-IP": ip},
        )

    for _ in range(throttle.MAX_PER_ACCOUNT_AND_IP):
        assert (await login("wrong", "8.8.8.8")).status_code == 401
    refused = await login(PASSWORD, "8.8.8.8")
    assert refused.status_code == 429
    assert "retry-after" in refused.headers
    assert (await login(PASSWORD, "8.8.4.4")).status_code == 200
