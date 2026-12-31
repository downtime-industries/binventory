"""Working out which app is asking, without trusting what it says."""

import json

import httpx
import pytest

from app.auth import oauth_clients
from app.auth.oauth_clients import Client, ClientError, allows_redirect, get_client, is_public_address, register

URL = "https://app.example/client.json"


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(oauth_clients, "_fetches", oauth_clients.RateLimiter(60))
    oauth_clients._cache.clear()


def _document(**changes):
    return {"client_id": URL, "client_name": "App", "redirect_uris": ["https://app.example/cb"], **changes}


def _serve(monkeypatch, document):
    calls = []

    async def fetch(url):
        calls.append(url)
        return document if isinstance(document, bytes) else json.dumps(document).encode()

    monkeypatch.setattr(oauth_clients, "_fetch", fetch)
    return calls


class _Stream(httpx.AsyncByteStream):
    async def __aiter__(self):
        for _ in range(10):
            yield b"x" * 3000


# --- Registration ---


async def test_registration_round_trip():
    client = register({"client_name": " Cur\nsor\u202e ", "redirect_uris": ["cursor://anysphere.x/oauth/callback"]})
    assert client.name == "Cur sor" and client.host is None
    assert await get_client(client.id, "ip") == client


async def test_an_edited_registration_is_refused():
    client = register({"redirect_uris": ["https://a.example/cb"]})
    other = register({"redirect_uris": ["https://b.example/cb"]})
    forged = f"{other.id.rpartition('.')[0]}.{client.id.rpartition('.')[2]}"
    with pytest.raises(ClientError):
        await get_client(forged, "ip")


@pytest.mark.parametrize(
    "uris",
    [
        None, [], "https://a.example/cb", [1], ["/cb"], ["https://a.example/cb"] * 11,
        ["http://a.example/cb"], ["http://localhost.evil.example/cb"], ["http://localhost@evil.example/cb"],
        ["https://user@a.example/cb"], ["https://a.example/cb#x"], ["https://a.example/cb#"],
        ["javascript://a.example/%0aalert(1)"], ["JavaScript://a.example/%0aalert(1)"], ["javascript:alert(1)"],
        ["data://text/html,x"], ["file://host/x"], ["https://a.example\\@evil.example/"],
        ["https://a.example/c b"], ["https://a.example/\r\nSet-Cookie:x"], ["https://a.example:x/"],
        ["https://a.example/" + "x" * 600],
    ],
)  # fmt: skip
def test_unsafe_redirects_are_refused(uris):
    with pytest.raises(ClientError):
        register({"redirect_uris": uris})


# --- Returning to the app ---


@pytest.mark.parametrize(
    "registered, asked, allowed",
    [
        ("http://localhost/callback", "http://localhost:3118/callback", True),
        ("http://127.0.0.1:1/callback", "http://127.0.0.1:2/callback", True),
        ("http://[::1]/callback", "http://[::1]:2/callback", True),
        ("http://localhost/callback", "http://127.0.0.1:3118/callback", False),
        ("http://localhost/callback", "http://localhost:3118/other", False),
        ("http://localhost/callback", "https://localhost:3118/callback", False),
        ("http://localhost/callback", "http://localhost:3118/callback?x=1", False),
        ("https://a.example/cb", "https://a.example:8443/cb", False),
        ("https://a.example/cb", "https://a.example/cb?x=1", False),
        ("https://a.example/cb", "", False),
    ],
)
def test_only_the_port_of_a_local_app_may_differ(registered, asked, allowed):
    assert allows_redirect(Client("c", "c", None, (registered,)), asked) is allowed


# --- Published documents ---


async def test_document_is_read_once(monkeypatch):
    calls = _serve(monkeypatch, _document())
    client = await get_client(URL, "ip")
    assert (client.name, client.host, client.label) == ("App", "app.example", "App (app.example)")
    await get_client(URL, "ip")
    assert calls == [URL]


async def test_chatgpt_style_document_is_accepted(monkeypatch):
    methods = {
        "token_endpoint_auth_method": "private_key_jwt",
        "token_endpoint_auth_methods_supported": ["none", "private_key_jwt"],
    }
    _serve(monkeypatch, _document(**methods))
    assert await get_client(URL, "ip")


@pytest.mark.parametrize(
    "document",
    [
        _document(client_id="https://other.example/client.json"),
        _document(redirect_uris=["http://evil.example/cb"]),
        _document(redirect_uris=None),
        _document(token_endpoint_auth_method="private_key_jwt"),
        _document(token_endpoint_auth_methods_supported=5),
        b"not json", b"[]", b"\xff", b"[" * 100_000,
    ],
)  # fmt: skip
async def test_bad_documents_are_refused(monkeypatch, document):
    _serve(monkeypatch, document)
    with pytest.raises(ClientError):
        await get_client(URL, "ip")


@pytest.mark.parametrize(
    "url",
    [
        "http://app.example/c.json", "https://app.example", "https://app.example/", "https://localhost/c.json",
        "https://127.0.0.1/c.json", "https://[::1]/c.json", "https://app.example:8443/c.json",
        "https://app.example/a/../c.json", "https://u@app.example/c.json", "https://app.example/c.json#x",
        "https://app.example/" + "x" * 5000, "",
    ],
)  # fmt: skip
async def test_other_addresses_are_never_fetched(monkeypatch, url):
    calls = _serve(monkeypatch, _document())
    with pytest.raises(ClientError):
        await get_client(url, "ip")
    assert calls == []


async def test_fetches_are_limited(monkeypatch):
    calls = _serve(monkeypatch, b"not json")
    for _ in range(oauth_clients.FETCHES_PER_IP_PER_MINUTE + 5):
        with pytest.raises(ClientError):
            await get_client(URL, "ip")
    assert len(calls) == oauth_clients.FETCHES_PER_IP_PER_MINUTE


@pytest.mark.parametrize(
    "address, public",
    [
        ("93.184.216.34", True), ("2606:4700::1", True), ("10.0.0.1", False), ("127.0.0.1", False),
        ("192.168.1.1", False), ("172.18.0.5", False), ("169.254.169.254", False), ("100.64.0.1", False),
        ("0.0.0.0", False), ("224.0.0.1", False), ("::1", False), ("fd00::1", False), ("fe80::1", False),
        ("::ffff:10.0.0.1", False), ("::ffff:93.184.216.34", True), ("64:ff9b::a00:1", False), ("2002:a00:1::", False),
    ],
)  # fmt: skip
def test_public_addresses(address, public):
    assert is_public_address(address) is public


@pytest.mark.parametrize("addresses", [["10.0.0.1"], ["93.184.216.34", "10.0.0.1"], []])
async def test_a_name_pointing_inside_is_never_connected_to(monkeypatch, addresses):
    async def resolve(host):
        return addresses

    def no_client(**kwargs):
        raise AssertionError("connected")

    monkeypatch.setattr(oauth_clients, "_resolve", resolve)
    monkeypatch.setattr(httpx, "AsyncClient", no_client)
    with pytest.raises(ClientError, match="isn't public"):
        await get_client(URL, "ip")


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(302, headers={"location": "http://10.0.0.1/"}),
        httpx.Response(200, stream=_Stream()),
        httpx.Response(200, headers={"content-encoding": "gzip"}, content=b""),
        httpx.Response(404),
    ],
)
async def test_fetch_connects_to_the_checked_address_and_stops_early(monkeypatch, response):
    requests = []

    def handle(request):
        requests.append(request)
        return response

    async def resolve(host):
        return ["93.184.216.34"]

    real = httpx.AsyncClient
    monkeypatch.setattr(oauth_clients, "_resolve", resolve)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw))
    with pytest.raises(ClientError):
        await get_client(URL, "ip")
    [request] = requests
    assert request.url.host == "93.184.216.34" and request.headers["host"] == "app.example"
    assert request.extensions["sni_hostname"] == "app.example"
