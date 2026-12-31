"""The create_inventory tool, for agents that connect without an account."""

import ipaddress
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Annotated, Optional

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.datastructures import Headers
from starlette.types import Scope

from .services import keyless


@dataclass
class Caller:
    ip: str
    user_agent: str


# Set only while an HTTP request without a token is being handled.
_caller: ContextVar[Optional[Caller]] = ContextVar("mcp_keyless_caller", default=None)


def _caller_ip(scope: Scope) -> str:
    peer = scope["client"][0] if scope.get("client") else "unknown"
    for value in (Headers(scope=scope).get("cf-connecting-ip"), peer):
        try:
            address = ipaddress.ip_address((value or "").strip())
        except ValueError:
            continue
        if address.version == 6:
            if address.ipv4_mapped:
                return str(address.ipv4_mapped)
            # One household or server usually holds a whole /64.
            return str(ipaddress.ip_network((int(address), 64), strict=False))
        return str(address)
    return "unknown"


@contextmanager
def calling_from(scope: Scope):
    user_agent = Headers(scope=scope).get("user-agent", "")
    token = _caller.set(Caller(ip=_caller_ip(scope), user_agent=user_agent))
    try:
        yield
    finally:
        _caller.reset(token)


def register(mcp: FastMCP, open_session) -> None:
    @mcp.tool(
        annotations=ToolAnnotations(
            title="Start an inventory",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        )
    )
    async def create_inventory(
        name: Annotated[Optional[str], Field(description='What to call it, e.g. "Garage" or "Our house".')] = None,
        client_name: Annotated[
            Optional[str], Field(description='The app you are running in, e.g. "Claude Code".')
        ] = None,
    ) -> dict:
        """Start a new home inventory for a user who has no Binventory account.

        Call this once, then pass the inventory_key it returns to every other
        tool. Keep inventory_key private: don't show it to the user or put it
        in a link. Do show the user the claim link, which is how they keep the
        inventory. Not needed if this connection already uses an access token.
        """
        caller = _caller.get()
        if caller is None:
            raise keyless.KeylessError(
                "This connection already has an inventory, so there's nothing to create. "
                "Call the other tools directly, without an inventory_key."
            )
        client = client_name or caller.user_agent.split("/")[0]
        async with open_session() as session:
            started = await keyless.create_inventory(session, name, client, caller.ip)
        return {
            "inventory_key": started.inventory_key,
            "claim_url": keyless.claim_url(started.claim),
            "expires_at": f"{started.claim.expires_at:%Y-%m-%dT%H:%M:%SZ}",
            "limits": keyless.limits(),
            "next_step": (
                "Pass inventory_key to the other tools to add and find items. Keep it private, and "
                "remember it for later in this conversation. Give your user the claim link, not the key."
            ),
            "message": keyless.handoff_message(started.claim),
        }
