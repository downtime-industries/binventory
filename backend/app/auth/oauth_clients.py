"""Who is asking for access: the apps that may start an OAuth sign-in.

An app identifies itself in one of two ways, and neither needs a table:

- Its client_id is the https address of a JSON document about itself (a Client
  ID Metadata Document). Claude and ChatGPT do this. The address proves which
  site the app belongs to.
- It registered first (RFC 7591). The client_id we hand out is the
  registration itself, signed, so anyone may register without filling a
  database. Nothing about such an app is verified.
"""

import asyncio
import base64
import hashlib
import hmac
import ipaddress
import json
import re
import socket
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit

import httpx

from ..core.config import SECRET_KEY
from ..services.keyless import RateLimiter

MAX_URI_LENGTH = 500
MAX_REDIRECT_URIS = 10
MAX_NAME_LENGTH = 60
MAX_CLIENT_ID_LENGTH = 3000
MAX_DOCUMENT_BYTES = 20_000
FETCH_TIMEOUT_SECONDS = 6
CACHE_SECONDS = 600
CACHE_SIZE = 500

LOOPBACK = {"localhost", "127.0.0.1", "::1"}
# Schemes that a browser would run or open itself, rather than hand to an app.
UNSAFE_SCHEMES = {
    "about", "blob", "chrome", "data", "file", "filesystem", "ftp", "intent",
    "javascript", "mailto", "resource", "vbscript", "view-source", "ws", "wss",
}  # fmt: skip


class ClientError(ValueError):
    """The app can't be identified. The text is safe to show."""


@dataclass(frozen=True)
class Client:
    id: str
    name: str
    # The site the app proved it belongs to, or None if it proved nothing.
    host: Optional[str]
    redirect_uris: tuple[str, ...]

    @property
    def label(self) -> str:
        return f"{self.name} ({self.host})" if self.host else self.name


def _clean_name(value) -> str:
    text = value if isinstance(value, str) else ""
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return text[:MAX_NAME_LENGTH].strip()


def _split(uri: str):
    """urlsplit, but raising ClientError and refusing what browsers and
    Python might read differently."""
    if not isinstance(uri, str) or len(uri) > MAX_URI_LENGTH or not re.fullmatch(r"[!-\[\]-~]+", uri):
        raise ClientError("an address is too long or has characters that aren't allowed")
    try:
        parts = urlsplit(uri)
        parts.port  # noqa: B018 - raises if it isn't a number
    except ValueError:
        raise ClientError("an address isn't valid")
    if not parts.hostname or parts.fragment or "#" in uri or "@" in parts.netloc:
        raise ClientError("an address isn't valid")
    return parts


def is_loopback(uri: str) -> bool:
    parts = _split(uri)
    return parts.scheme == "http" and parts.hostname in LOOPBACK


def _check_redirect_uri(uri: str) -> str:
    scheme = _split(uri).scheme
    if scheme == "http" and not is_loopback(uri):
        raise ClientError("redirect_uris must use https, unless they are on this computer")
    if scheme in UNSAFE_SCHEMES or "://" not in uri:
        raise ClientError("a redirect_uri uses a scheme that isn't allowed")
    return uri


def _check_redirect_uris(uris) -> tuple[str, ...]:
    if not isinstance(uris, list) or not 1 <= len(uris) <= MAX_REDIRECT_URIS:
        raise ClientError(f"redirect_uris must list 1 to {MAX_REDIRECT_URIS} addresses")
    return tuple(_check_redirect_uri(uri) for uri in uris)


def allows_redirect(client: Client, uri: str) -> bool:
    """Exact match, except that an app on this computer picks its port when
    it starts (RFC 8252)."""
    if uri in client.redirect_uris:
        return True
    try:
        if not is_loopback(uri):
            return False
        wanted = _split(uri)
        for allowed in filter(is_loopback, client.redirect_uris):
            parts = _split(allowed)
            if (parts.hostname, parts.path, parts.query) == (wanted.hostname, wanted.path, wanted.query):
                return True
    except ClientError:
        pass
    return False


# --- Apps that registered ---

_REGISTERED = "app."


def _sign(payload: str) -> str:
    digest = hmac.new(SECRET_KEY.encode(), f"oauth-client:{payload}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def register(metadata: dict) -> Client:
    uris = _check_redirect_uris(metadata.get("redirect_uris"))
    name = _clean_name(metadata.get("client_name")) or "Unnamed app"
    document = json.dumps([name, uris], separators=(",", ":"), ensure_ascii=False)
    payload = base64.urlsafe_b64encode(document.encode()).decode().rstrip("=")
    client_id = f"{_REGISTERED}{payload}.{_sign(payload)}"
    if len(client_id) > MAX_CLIENT_ID_LENGTH:
        raise ClientError("the registration is too long")
    return Client(client_id, name, None, uris)


def _registered(client_id: str) -> Client:
    payload, _, signature = client_id[len(_REGISTERED) :].partition(".")
    if not signature.isascii() or not payload.isascii() or not hmac.compare_digest(_sign(payload), signature):
        raise ClientError("this app isn't registered here")
    name, uris = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    return Client(client_id, name, None, tuple(uris))


# --- Apps that publish a document ---

_cache: OrderedDict[str, tuple[Client, float]] = OrderedDict()
_fetches = RateLimiter(60)
FETCHES_PER_IP_PER_MINUTE = 20
FETCHES_PER_MINUTE = 120

# IPv6 ranges that carry an IPv4 address inside them.
_TRANSLATED = [ipaddress.ip_network(n) for n in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32")]


def is_public_address(value: str) -> bool:
    address = ipaddress.ip_address(value)
    if address.version == 6:
        if address.ipv4_mapped:
            address = address.ipv4_mapped
        elif any(address in network for network in _TRANSLATED):
            return False
    return address.is_global and not address.is_multicast


async def _resolve(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos]


async def fetch_public(url: str, accept: str, max_bytes: int) -> bytes:
    """Anyone can make us fetch an address, so it must never reach our own
    network: every address the name has must be public, and we connect to the
    one we checked instead of looking the name up again."""
    parts = _split(url)
    addresses = await _resolve(parts.hostname)
    if not addresses or not all(is_public_address(a) for a in addresses):
        raise ClientError("the address isn't public")
    address = next((a for a in addresses if ":" not in a), f"[{addresses[0]}]")
    target = f"https://{address}{parts.path}" + (f"?{parts.query}" if parts.query else "")

    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=FETCH_TIMEOUT_SECONDS) as http:
        async with http.stream(
            "GET",
            target,
            headers={
                "Host": parts.hostname,
                "Accept": accept,
                "Accept-Encoding": "identity",
                "User-Agent": "Binventory",
            },
            # The certificate still has to be for the name, not the address.
            extensions={"sni_hostname": parts.hostname},
        ) as response:
            if response.status_code != 200 or response.headers.get("content-encoding", "identity") != "identity":
                raise ClientError("the address couldn't be read")
            body = b""
            async for chunk in response.aiter_raw():
                body += chunk
                if len(body) > max_bytes:
                    raise ClientError("the reply is too long")
            return body


async def _fetch(url: str) -> bytes:
    return await fetch_public(url, "application/json", MAX_DOCUMENT_BYTES)


def _is_document_url(client_id: str) -> bool:
    try:
        parts = _split(client_id)
    except ClientError:
        return False
    try:
        ipaddress.ip_address(parts.hostname)
        return False
    except ValueError:
        pass
    return (
        parts.scheme == "https"
        and parts.port in (None, 443)
        and "." in parts.hostname
        and len(parts.path) > 1
        and not {".", ".."} & set(parts.path.split("/"))
    )


async def _published(client_id: str, ip: str) -> Client:
    cached = _cache.get(client_id)
    if cached and cached[1] > time.monotonic():
        return cached[0]

    if _fetches.wait_seconds(("ip", ip), FETCHES_PER_IP_PER_MINUTE) or _fetches.wait_seconds("all", FETCHES_PER_MINUTE):
        raise ClientError("there were too many attempts. Wait a minute, then try again")
    _fetches.record(("ip", ip))
    _fetches.record("all")

    try:
        async with asyncio.timeout(FETCH_TIMEOUT_SECONDS):
            document = json.loads(await _fetch(client_id))
    except (httpx.HTTPError, httpx.InvalidURL, OSError, TimeoutError, ValueError, RecursionError) as exc:
        if isinstance(exc, ClientError):
            raise
        raise ClientError("the app's description couldn't be read")

    if not isinstance(document, dict) or document.get("client_id") != client_id:
        raise ClientError("the app's description is for a different app")
    methods = document.get("token_endpoint_auth_methods_supported") or [
        document.get("token_endpoint_auth_method", "none")
    ]
    if not isinstance(methods, list) or "none" not in methods:
        raise ClientError("the app needs a way to sign in that isn't supported here")

    host = urlsplit(client_id).hostname
    client = Client(
        id=client_id,
        name=_clean_name(document.get("client_name")) or host,
        host=host,
        redirect_uris=_check_redirect_uris(document.get("redirect_uris")),
    )
    _cache[client_id] = (client, time.monotonic() + CACHE_SECONDS)
    _cache.move_to_end(client_id)
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return client


async def get_client(client_id: str, ip: str) -> Client:
    if len(client_id) <= MAX_CLIENT_ID_LENGTH:
        if client_id.startswith(_REGISTERED):
            return _registered(client_id)
        if _is_document_url(client_id):
            return await _published(client_id, ip)
    raise ClientError("this app isn't registered here")
