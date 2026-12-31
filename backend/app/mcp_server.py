"""MCP server exposing Binventory's inventory as tools for an agent harness.

Defines the `mcp` FastMCP instance and its tools. Two ways it actually gets
served:

- The streamable-http transport is mounted directly into the main FastAPI
  app (`app/main.py`, at `/mcp`) - this is what remote clients (Open WebUI,
  ChatGPT connectors, Claude.ai custom connectors, etc.) hit in the normal
  case, riding the same process/port as the REST API.
- This file can also run standalone as its own process (`python -m
  app.mcp_server`), sharing the same database as the FastAPI backend. Only
  needed for the stdio transport (a locally-spawned trusted subprocess -
  not available any other way) or if you specifically want MCP traffic
  fully isolated from the API process.

It talks directly to the services layer used by the REST API, so behavior -
location get-or-create resolution, tag handling, recursive location stats -
stays in one place.

Usage (standalone process only - see above):
    python -m app.mcp_server                       # stdio transport (default)
    MCP_TRANSPORT=streamable-http python -m app.mcp_server   # HTTP transport, isolated from the API process

Environment:
    DATABASE_URL      - same variable the API server reads (defaults to the
                         same binventory.db file so both stay in sync)
    MCP_TRANSPORT     - "stdio" (default), "streamable-http", or "sse"
    MCP_HOST/MCP_PORT - only used for the HTTP transports
    MCP_WORKSPACE_ID  - which workspace a *stdio* server operates on.
                         Optional if there's exactly one workspace in the
                         database (true for every self-hosted install);
                         required once a second workspace exists. stdio is
                         inherently a single local trusted subprocess (no
                         per-request identity is possible over a pipe), so
                         it keeps this simple env-var/auto-detect model.

For the HTTP transports (streamable-http, sse - what the hosted product
uses so one running server can serve many customer workspaces), workspace
identity instead comes from a per-request `Authorization: Bearer <token>`
header, checked against the `mcp_credentials` table (see
`services/mcp_credentials.py`). Each credential is scoped to exactly one
workspace and to a role - read_only or read_write - and is independently
revocable, mirroring how the hosted API's own tokens work. Create one via
`POST /api/mcp-credentials` (workspace owner only).
"""

import asyncio
import contextvars
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Optional

import uvicorn
from mcp.server.fastmcp import FastMCP
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from . import mcp_keyless, services
from .core import config
from .database.session import AsyncSessionLocal, init_db
from .models import MCPCredentialScope, Workspace
from .schemas import ItemCreate, ItemUpdate, LocationType
from .services import keyless
from .services.items import ItemError

mcp = FastMCP(
    "Binventory",
    # Each request stands alone. A stateful session keeps running as whoever
    # opened it, so a caller whose token was revoked could drop the header and
    # carry on as an anonymous one. This also survives a server restart.
    stateless_http=True,
    instructions=(
        "Tools for querying and managing a physical inventory of items stored "
        "in a hierarchy of areas, containers, and bins. Items can also carry "
        "free-form tags. Use list_locations/get_location to browse the "
        "storage hierarchy, and search_inventory or list_items to find items. "
        "Use check_out_item when someone takes an item to use it, "
        "list_checked_out_items to see what's currently out, and "
        "check_in_item to put an item back (defaults to wherever it was "
        "checked out from)."
    ),
)


@dataclass
class _MCPAuthContext:
    workspace_id: int
    scope: MCPCredentialScope


# Set for an HTTP request that sent no token. It must never be confused with
# "no context at all", which means a trusted stdio process.
_mcp_anonymous: contextvars.ContextVar[bool] = contextvars.ContextVar("mcp_anonymous", default=False)

_mcp_auth_ctx: contextvars.ContextVar[Optional[_MCPAuthContext]] = contextvars.ContextVar(
    "mcp_auth_ctx", default=None
)


# Room for a full bulk_import. The SDK reads the whole body into memory.
MAX_BODY_BYTES = 4 * 1024 * 1024


class BodyLimitMiddleware:
    """Anyone may post to /mcp when keyless is on, so cap what is buffered."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        too_large = JSONResponse({"error": "request too large"}, status_code=413)
        declared = dict(scope["headers"]).get(b"content-length", b"0")
        if not declared.isdigit() or int(declared) > MAX_BODY_BYTES:
            await too_large(scope, receive, send)
            return

        # A chunked request declares no length, so read it here and count.
        messages, size = [], 0
        while True:
            message = await receive()
            messages.append(message)
            size += len(message.get("body", b""))
            if size > MAX_BODY_BYTES:
                await too_large(scope, receive, send)
                return
            if message["type"] != "http.request" or not message.get("more_body"):
                break

        async def replay():
            return messages.pop(0) if messages else await receive()

        await self.app(scope, replay, send)


class MCPTokenAuthMiddleware:
    """Raw ASGI middleware (not Starlette's BaseHTTPMiddleware, which runs
    the downstream app in a separate spawned task) so the auth contextvar
    it sets is guaranteed visible to tool calls handled later in the same
    request - identical propagation guarantee to the MCP SDK's own
    AuthContextMiddleware, just backed by our own workspace-bound token
    table instead of full OAuth."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope["headers"])
        auth_header = headers.get(b"authorization", b"").decode("latin-1")
        if not auth_header and config.KEYLESS_ENABLED:
            # Let the client connect and list tools. Every tool that touches
            # data still needs an inventory_key - see open_inventory.
            anonymous_token = _mcp_anonymous.set(True)
            try:
                with mcp_keyless.calling_from(scope):
                    await self.app(scope, receive, send)
            finally:
                _mcp_anonymous.reset(anonymous_token)
            return

        if not auth_header.lower().startswith("bearer "):
            response = JSONResponse({"error": "missing bearer token"}, status_code=401)
            await response(scope, receive, send)
            return

        token = auth_header[len("bearer "):]
        async with AsyncSessionLocal() as session:
            credential = await services.mcp_credentials.get_credential_by_token(session, token)
            if credential is not None and not await _claim_is_active(session, credential.workspace_id):
                credential = None
            if credential is not None:
                # Re-checked on every request (not just at credential
                # creation) so a plan downgrade revokes MCP access
                # immediately, not just for tokens created after the
                # downgrade - one extra indexed lookup in a session this
                # middleware already opens per request.
                effective = await services.entitlements.get_effective_entitlements(
                    session, credential.workspace_id
                )

        if credential is None:
            response = JSONResponse({"error": "invalid or revoked token"}, status_code=401)
            await response(scope, receive, send)
            return

        if not effective.mcp_enabled:
            response = JSONResponse(
                {"error": "MCP access is not included in this workspace's current plan"}, status_code=402
            )
            await response(scope, receive, send)
            return

        ctx_token = _mcp_auth_ctx.set(
            _MCPAuthContext(workspace_id=credential.workspace_id, scope=credential.scope)
        )
        try:
            await self.app(scope, receive, send)
        finally:
            _mcp_auth_ctx.reset(ctx_token)


NEEDS_KEY = (
    "No inventory selected. Call create_inventory to start one without an account, "
    "then pass the inventory_key it returns to every other tool. If the user already "
    "has an account, they can create a token on the Agent access page instead."
)


async def _claim_is_active(session, workspace_id: int) -> bool:
    claim = await keyless.get_claim(session, workspace_id)
    return claim is None or keyless.is_active(claim)


@dataclass
class Inventory:
    """One tool call's access to one workspace."""

    session: AsyncSession
    workspace_id: int
    message: Optional[str]

    def reply(self, data: dict) -> dict:
        """Adds the claim link for the agent to pass on, while there is one."""
        return {**data, "message": self.message} if self.message else data


@asynccontextmanager
async def open_inventory(inventory_key: Optional[str] = None, write: bool = False):
    """Resolves which workspace a tool call may use, and checks its scope.

    A bearer token on the connection wins, and an inventory_key alongside it
    is ignored rather than allowed to switch workspaces.
    """
    async with AsyncSessionLocal() as session:
        ctx = _mcp_auth_ctx.get()
        if ctx is None and _mcp_anonymous.get():
            if not inventory_key:
                raise ValueError(NEEDS_KEY)
            credential = await services.mcp_credentials.get_credential_by_token(session, inventory_key)
            if credential is None or not await _claim_is_active(session, credential.workspace_id):
                raise ValueError(
                    "That inventory_key is unknown, revoked or expired. Check it matches the one "
                    "create_inventory returned, or call create_inventory to start again."
                )
            effective = await services.entitlements.get_effective_entitlements(
                session, credential.workspace_id
            )
            if not effective.mcp_enabled:
                raise ValueError("Agent access isn't included in this inventory's current plan.")
            ctx = _MCPAuthContext(workspace_id=credential.workspace_id, scope=credential.scope)

        if write and ctx is not None and ctx.scope == MCPCredentialScope.read_only:
            raise ValueError(
                "This key is read-only, so it can't make changes. Ask the user for a "
                "read and write token from the Agent access page."
            )

        workspace_id = ctx.workspace_id if ctx else await _resolve_workspace_id(session)
        claim = await keyless.get_claim(session, workspace_id)
        keyless.count_request(claim)
        yield Inventory(session, workspace_id, keyless.handoff_message(claim))


mcp_keyless.register(mcp, lambda: AsyncSessionLocal())


def _item_to_dict(item) -> dict:
    location = item.location
    checked_out_from = item.checked_out_from
    return {
        "id": item.id,
        "name": item.name,
        "description": item.description,
        "quantity": item.quantity,
        "cost": item.cost,
        "url": item.url,
        "area": location.area.name if location and location.area else None,
        "container": location.container.name if location and location.container else None,
        "bin": location.bin.name if location and location.bin else None,
        "tags": [t.name for t in item.tags],
        "created_at": item.created_at.isoformat(),
        "updated_at": item.updated_at.isoformat(),
        "checked_out": item.checked_out_at is not None,
        "checked_out_at": item.checked_out_at.isoformat() if item.checked_out_at else None,
        "checked_out_from_area": (
            checked_out_from.area.name if checked_out_from and checked_out_from.area else None
        ),
        "checked_out_from_container": (
            checked_out_from.container.name if checked_out_from and checked_out_from.container else None
        ),
        "checked_out_from_bin": (
            checked_out_from.bin.name if checked_out_from and checked_out_from.bin else None
        ),
    }


def _location_to_dict(loc) -> dict:
    return {
        "id": loc.id,
        "name": loc.name,
        "type": loc.type.value,
        "parent_id": loc.parent_id,
        "parent_name": loc.parent_name,
        "item_count": loc.item_count,
        "total_quantity": loc.total_quantity,
    }


async def _resolve_workspace_id(session) -> int:
    auth_ctx = _mcp_auth_ctx.get()
    if auth_ctx is not None:
        # HTTP transport: workspace comes from the caller's credential,
        # never from anything client-supplied beyond the bearer token.
        return auth_ctx.workspace_id

    if _mcp_anonymous.get():
        raise ValueError(NEEDS_KEY)

    env_value = os.environ.get("MCP_WORKSPACE_ID")
    if env_value:
        return int(env_value)

    workspaces = (await session.execute(select(Workspace))).scalars().all()
    if len(workspaces) == 1:
        return workspaces[0].id
    if not workspaces:
        raise ValueError(
            "No workspace exists yet - create one via the web app first, or set MCP_WORKSPACE_ID."
        )
    raise ValueError(
        "Multiple workspaces exist - set the MCP_WORKSPACE_ID environment variable "
        "to the one this server should operate on."
    )


def _require_write_access() -> None:
    auth_ctx = _mcp_auth_ctx.get()
    if auth_ctx is not None and auth_ctx.scope == MCPCredentialScope.read_only:
        raise ValueError("This MCP credential is read-only and cannot make changes.")


@mcp.tool()
async def list_items(
    search: Optional[str] = None,
    location_id: Optional[int] = None,
    tag: Optional[str] = None,
    limit: int = 50,
    skip: int = 0,
) -> dict:
    """List/search inventory items.

    search matches item name/description, and also the name of the area,
    container, bin, or tag it's associated with. location_id filters to items
    stored at that location or anywhere underneath it (e.g. an area's id
    matches items in any of its containers/bins too). tag filters to items
    carrying that exact tag name.
    """
    async with AsyncSessionLocal() as session:
        workspace_id = await _resolve_workspace_id(session)
        items, total = await services.items.list_items(
            session, workspace_id, search=search, location_id=location_id, tag=tag, skip=skip, limit=limit
        )
        return {"items": [_item_to_dict(i) for i in items], "total": total}


@mcp.tool()
async def get_item(item_id: int) -> dict:
    """Get full detail for a single item by id."""
    async with AsyncSessionLocal() as session:
        workspace_id = await _resolve_workspace_id(session)
        item = await services.items.get_item(session, workspace_id, item_id)
        if item is None:
            raise ValueError(f"Item {item_id} not found")
        return _item_to_dict(item)


@mcp.tool()
async def create_item(
    name: str,
    description: Optional[str] = None,
    area: Optional[str] = None,
    container: Optional[str] = None,
    bin: Optional[str] = None,
    quantity: int = 1,
    cost: float = 0.0,
    url: Optional[str] = None,
    tags: Optional[list[str]] = None,
) -> dict:
    """Create a new inventory item.

    area/container/bin are plain names - if they don't already exist they are
    created automatically, nested in that order (bin under container under
    area). Any of the three may be omitted. tags are similarly created on
    first use.
    """
    _require_write_access()
    async with AsyncSessionLocal() as session:
        workspace_id = await _resolve_workspace_id(session)
        data = ItemCreate(
            name=name,
            description=description,
            area=area,
            container=container,
            bin=bin,
            quantity=quantity,
            cost=cost,
            url=url,
            tags=tags,
        )
        item = await services.items.create_item(session, workspace_id, data)
        return _item_to_dict(item)


@mcp.tool()
async def update_item(
    item_id: int,
    name: Optional[str] = None,
    description: Optional[str] = None,
    area: Optional[str] = None,
    container: Optional[str] = None,
    bin: Optional[str] = None,
    quantity: Optional[int] = None,
    cost: Optional[float] = None,
    url: Optional[str] = None,
    tags: Optional[list[str]] = None,
) -> dict:
    """Update an item. Only the fields you pass are changed.

    To move an item, pass the location levels you want to change - e.g.
    passing only bin="Bin 3" moves it to that bin while keeping its current
    area/container. Pass an empty string for area/container/bin to clear that
    level. Passing tags replaces the item's entire tag list.
    """
    _require_write_access()
    async with AsyncSessionLocal() as session:
        workspace_id = await _resolve_workspace_id(session)
        data = ItemUpdate(
            name=name,
            description=description,
            area=area,
            container=container,
            bin=bin,
            quantity=quantity,
            cost=cost,
            url=url,
            tags=tags,
        )
        item = await services.items.update_item(session, workspace_id, item_id, data)
        if item is None:
            raise ValueError(f"Item {item_id} not found")
        return _item_to_dict(item)


@mcp.tool()
async def delete_item(item_id: int) -> dict:
    """Delete an item by id."""
    _require_write_access()
    async with AsyncSessionLocal() as session:
        workspace_id = await _resolve_workspace_id(session)
        deleted = await services.items.delete_item(session, workspace_id, item_id)
        if not deleted:
            raise ValueError(f"Item {item_id} not found")
        return {"deleted": True, "item_id": item_id}


@mcp.tool()
async def check_out_item(item_id: int) -> dict:
    """Check out an item - unassigns it from its bin because it's being
    taken to use, while remembering exactly which area/container/bin it
    came from. Use list_checked_out_items to see everything currently
    checked out, and check_in_item to put an item back."""
    _require_write_access()
    async with AsyncSessionLocal() as session:
        workspace_id = await _resolve_workspace_id(session)
        try:
            item = await services.items.check_out_item(session, workspace_id, item_id)
        except ItemError as exc:
            raise ValueError(str(exc))
        if item is None:
            raise ValueError(f"Item {item_id} not found")
        return _item_to_dict(item)


@mcp.tool()
async def check_in_item(
    item_id: int,
    area: Optional[str] = None,
    container: Optional[str] = None,
    bin: Optional[str] = None,
) -> dict:
    """Check a checked-out item back in, returning it to storage.

    Omit area/container/bin entirely to put it back exactly where it was
    checked out from - the sensible default when someone just wants to
    return something. Pass any of them to send it somewhere else instead;
    e.g. bin="Bin 5" alone keeps the same area/container it came from but
    moves it to a different bin within that container.
    """
    _require_write_access()
    async with AsyncSessionLocal() as session:
        workspace_id = await _resolve_workspace_id(session)
        try:
            item = await services.items.check_in_item(
                session, workspace_id, item_id, area=area, container=container, bin=bin
            )
        except ItemError as exc:
            raise ValueError(str(exc))
        if item is None:
            raise ValueError(f"Item {item_id} not found")
        return _item_to_dict(item)


@mcp.tool()
async def list_checked_out_items() -> list[dict]:
    """List every item that's currently checked out (in use, not in any
    bin), along with the area/container/bin it should be returned to."""
    async with AsyncSessionLocal() as session:
        workspace_id = await _resolve_workspace_id(session)
        items = await services.items.list_checked_out_items(session, workspace_id)
        return [_item_to_dict(i) for i in items]


@mcp.tool()
async def list_locations(
    type: Optional[str] = None,
    parent_id: Optional[int] = None,
    search: Optional[str] = None,
) -> list[dict]:
    """List areas/containers/bins.

    type filters to "area", "container", or "bin". parent_id filters to the
    direct children of a location (e.g. the containers within one area) -
    omit both to list every location of that type.
    """
    async with AsyncSessionLocal() as session:
        workspace_id = await _resolve_workspace_id(session)
        loc_type = LocationType(type) if type else None
        locations = await services.locations.list_locations(
            session, workspace_id, type=loc_type, parent_id=parent_id, search=search
        )
        return [_location_to_dict(loc) for loc in locations]


@mcp.tool()
async def get_location(location_id: int) -> dict:
    """Get detail for an area/container/bin: its breadcrumb, item/quantity
    totals (including everything nested underneath it), its direct child
    locations, and the items stored directly in it or its descendants."""
    async with AsyncSessionLocal() as session:
        workspace_id = await _resolve_workspace_id(session)
        detail = await services.locations.get_location_detail(session, workspace_id, location_id)
        if detail is None:
            raise ValueError(f"Location {location_id} not found")
        return {
            "id": detail.id,
            "name": detail.name,
            "type": detail.type.value,
            "item_count": detail.item_count,
            "total_quantity": detail.total_quantity,
            "breadcrumb": {
                "area": detail.breadcrumb.area.name if detail.breadcrumb.area else None,
                "container": detail.breadcrumb.container.name if detail.breadcrumb.container else None,
                "bin": detail.breadcrumb.bin.name if detail.breadcrumb.bin else None,
            },
            "children": [
                {"id": c.id, "name": c.name, "type": c.type.value, "item_count": c.item_count}
                for c in detail.children
            ],
            "children_total": detail.children_total,
            "items": [_item_to_dict(i) for i in detail.items],
        }


@mcp.tool()
async def list_tags() -> list[dict]:
    """List every tag in use, with how many items carry each one."""
    async with AsyncSessionLocal() as session:
        workspace_id = await _resolve_workspace_id(session)
        tags = await services.tags.list_tags(session, workspace_id)
        return [{"id": t.id, "name": t.name, "item_count": t.item_count} for t in tags]


@mcp.tool()
async def get_tag(name: str) -> dict:
    """Get detail for a tag: item/quantity totals and the items carrying it."""
    async with AsyncSessionLocal() as session:
        workspace_id = await _resolve_workspace_id(session)
        detail = await services.tags.get_tag_detail(session, workspace_id, name)
        if detail is None:
            raise ValueError(f"Tag '{name}' not found")
        return {
            "name": detail.name,
            "item_count": detail.item_count,
            "total_quantity": detail.total_quantity,
            "items": [_item_to_dict(i) for i in detail.items],
        }


@mcp.tool()
async def search_inventory(query: str, limit: int = 10) -> dict:
    """Fuzzy search across item names, areas, containers, bins, and tags.

    Good for "where is my X" style lookups - returns matching item names
    alongside any matching locations/tags so you can decide where to look
    next with list_items/get_location.
    """
    async with AsyncSessionLocal() as session:
        workspace_id = await _resolve_workspace_id(session)
        return await services.items.search_autocomplete(session, workspace_id, query, limit)


def main() -> None:
    asyncio.run(init_db())

    transport = os.environ.get("MCP_TRANSPORT", "stdio")
    if transport == "stdio":
        # Trusted local subprocess, no per-request credential to check -
        # workspace resolution falls back to MCP_WORKSPACE_ID/auto-detect.
        mcp.run(transport="stdio")
        return

    mcp.settings.host = os.environ.get("MCP_HOST", "127.0.0.1")
    mcp.settings.port = int(os.environ.get("MCP_PORT", "8765"))

    # Built ourselves (rather than mcp.run(transport=...)) so the bearer
    # token auth middleware sits in front of every request - FastMCP's own
    # `auth=`/`token_verifier=` machinery is built for full OAuth resource
    # server metadata discovery, which is more than a simple revocable API
    # token needs here.
    inner_app: Starlette = mcp.sse_app() if transport == "sse" else mcp.streamable_http_app()
    app = BodyLimitMiddleware(MCPTokenAuthMiddleware(inner_app))
    uvicorn.run(app, host=mcp.settings.host, port=mcp.settings.port)


if __name__ == "__main__":
    main()
