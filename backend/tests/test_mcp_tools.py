"""The MCP tools as an agent calls them: through the server, by name."""

import json
from contextlib import contextmanager
from datetime import datetime, timedelta

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import mcp_server
from app.models import Item, Location, MCPCredentialScope, Tag, WorkspaceClaim
from app.schemas import ItemCreate
from app.services import items as items_service
from app.services import mcp_credentials
from app.services.keyless import KeylessError

# create_inventory is the one tool that works without an inventory.
TOOLS = [t for t in mcp_server.mcp._tool_manager.list_tools() if t.name not in ("create_inventory", "sign_in")]
WRITE_TOOLS = [t for t in TOOLS if not t.annotations.readOnlyHint]


@pytest.fixture(autouse=True)
def _use_test_database(engine, monkeypatch):
    monkeypatch.setattr(mcp_server, "AsyncSessionLocal", async_sessionmaker(engine, expire_on_commit=False))


@contextmanager
def _signed_in(workspace_id, scope=MCPCredentialScope.read_write):
    token = mcp_server._mcp_auth_ctx.set(mcp_server._MCPAuthContext(workspace_id=workspace_id, scope=scope))
    try:
        yield
    finally:
        mcp_server._mcp_auth_ctx.reset(token)


@pytest.fixture
def as_workspace(workspace_id):
    with _signed_in(workspace_id):
        yield


async def call(tool, **arguments):
    [content] = await mcp_server.mcp.call_tool(tool, arguments)
    return json.loads(content.text)


async def refused(tool, **arguments) -> str:
    with pytest.raises(ToolError) as exc:
        await call(tool, **arguments)
    return str(exc.value)


async def _count(session, workspace_id, model):
    session.expire_all()
    stmt = select(func.count()).select_from(model).where(model.workspace_id == workspace_id)
    return (await session.execute(stmt)).scalar_one()


async def _drill(**extra):
    place = {"area": "Garage", "container": "Shelf", "bin": "Bin 3"}
    return (await call("add_item", name="Cordless drill", **{**place, **extra}))["added"]


# --- What every tool has in common ---


def test_tools_describe_themselves():
    assert {t.name for t in TOOLS} == {
        "find_item", "add_item", "move_item", "update_item", "remove_item", "check_out_item", "check_in_item",
        "list_checked_out", "list_items", "get_item", "list_location", "list_tags", "bulk_import",
    }  # fmt: skip
    for tool in TOOLS:
        assert tool.title and tool.annotations.title == tool.title
        hints = tool.annotations
        assert None not in (hints.readOnlyHint, hints.destructiveHint, hints.idempotentHint)
        assert hints.openWorldHint is False
        assert "Example: " + tool.name + "(" in tool.description
        assert "inventory_key" in tool.parameters["properties"]
        assert tool.parameters["additionalProperties"] is False


def _arguments(tool, item_id=1):
    samples = {"item_id": item_id, "name": "X", "query": "x", "items": [{"name": "X"}]}
    return {name: samples[name] for name in tool.parameters.get("required", [])}


@pytest.mark.parametrize("tool", WRITE_TOOLS, ids=lambda t: t.name)
async def test_read_only_access_cannot_write(tool, session, workspace_id):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Mug"))
    with _signed_in(workspace_id, MCPCredentialScope.read_only):
        assert "read-only" in await refused(tool.name, **_arguments(tool, item.id))
    assert await _count(session, workspace_id, Item) == 1


@pytest.mark.parametrize("tool", TOOLS, ids=lambda t: t.name)
async def test_no_token_and_no_key_points_to_create_inventory(tool, session, workspace_id):
    token = mcp_server._mcp_anonymous.set(True)
    try:
        assert "create_inventory" in await refused(tool.name, **_arguments(tool))
    finally:
        mcp_server._mcp_anonymous.reset(token)


async def test_inventory_key_works_and_replies_carry_the_claim_link(session, workspace_id):
    now = datetime.utcnow()
    session.add(
        WorkspaceClaim(workspace_id=workspace_id, nonce="n", created_at=now, expires_at=now + timedelta(days=7))
    )
    _, key = await mcp_credentials.create_credential(session, workspace_id, "k", MCPCredentialScope.read_write)
    token = mcp_server._mcp_anonymous.set(True)
    try:
        added = await call("add_item", name="Mug", inventory_key=key)
        assert "/claim/" in added["message"]
        item_id = added["added"]["id"]
        calls = [
            ("find_item", {"query": "mug"}),
            ("get_item", {"item_id": item_id}),
            ("list_items", {}),
            ("list_location", {}),
            ("list_tags", {}),
            ("list_checked_out", {}),
            ("update_item", {"item_id": item_id, "quantity": 2}),
            ("move_item", {"item_id": item_id, "area": "Kitchen"}),
            ("check_out_item", {"item_id": item_id}),
            ("check_in_item", {"item_id": item_id}),
            ("bulk_import", {"items": [{"name": "Cup"}]}),
            ("remove_item", {"item_id": item_id}),
        ]
        for tool, arguments in calls:
            assert "/claim/" in (await call(tool, inventory_key=key, **arguments))["message"], tool
    finally:
        mcp_server._mcp_anonymous.reset(token)


async def test_an_argument_a_tool_does_not_have_is_refused(as_workspace):
    item = await _drill()
    assert "bin" in await refused("update_item", item_id=item["id"], quantity=2, bin="Bin 9")
    assert "search" in await refused("list_items", search="drill")


ITEM_TOOLS = [t for t in TOOLS if "item_id" in t.parameters["properties"]]


@pytest.mark.parametrize("tool", ITEM_TOOLS, ids=lambda t: t.name)
async def test_another_workspaces_item_looks_like_no_item(tool, session, workspace_id, other_workspace_id):
    theirs = await items_service.create_item(
        session, other_workspace_id, ItemCreate(name="Secret", area="Vault")
    )
    extra = {"update_item": {"name": "Mine now"}, "move_item": {"area": "Here"}}.get(tool.name, {})
    with _signed_in(workspace_id):
        real = await refused(tool.name, item_id=theirs.id, **extra)
        missing = await refused(tool.name, item_id=99999, **extra)
    assert real.replace(str(theirs.id), "N") == missing.replace("99999", "N")
    assert "find_item" in real
    untouched = await items_service.get_item(session, other_workspace_id, theirs.id)
    assert untouched.name == "Secret" and untouched.checked_out_at is None
    assert await _count(session, workspace_id, Location) == 0


async def test_another_workspaces_names_and_places_stay_hidden(session, workspace_id, other_workspace_id):
    theirs = await items_service.create_item(
        session, other_workspace_id, ItemCreate(name="Secret lamp", area="Vault", tags=["hidden"])
    )
    with _signed_in(workspace_id):
        found = await call("find_item", query="secret lamp")
        assert found["matches"] == [] and found["suggestions"] == []
        for tool in ("list_location", "list_items"):
            real = await refused(tool, location_id=theirs.location.area.id)
            assert real.replace(str(theirs.location.area.id), "N") == (
                await refused(tool, location_id=99999)
            ).replace("99999", "N")
        assert "Closest" not in await refused("list_location", name="Vaults")
        assert "Closest" not in await refused("list_items", location="Vaults")
        assert "Closest" not in await refused("list_items", tag="hiden")
        assert (await call("list_tags"))["tags"] == []
        assert (await call("list_items"))["total"] == 0
        assert (await call("list_location"))["places"] == []

        # The same names again make new places here, not links to theirs.
        added = await call("add_item", name="Secret lamp", area="vault", tags=["hidden"])
        assert added["places_created"] == ["vault"] and "possible_duplicates" not in added
        imported = await call("bulk_import", items=[{"name": "Secret lamp", "area": "vault"}])
        assert imported["duplicates"][0]["existing"] == [
            {"id": added["added"]["id"], "name": "Secret lamp", "place": "vault"}
        ]
    assert await _count(session, other_workspace_id, Item) == 1


# --- Finding ---


async def test_find_item_says_where(as_workspace):
    item = await _drill(tags=["tools"])
    match = (await call("find_item", query="where is my drill?"))["matches"][0]
    assert (match["id"], match["where"]) == (item["id"], "Garage > Shelf > Bin 3")

    await call("check_out_item", item_id=item["id"])
    match = (await call("find_item", query="dril"))["suggestions"][0]
    assert match["confidence"] == "low"
    match = (await call("find_item", query="drill"))["matches"][0]
    assert match["where"] == "Checked out. Belongs in Garage > Shelf > Bin 3"
    assert match["checked_out"] is True


async def test_find_item_admits_when_there_is_nothing(as_workspace):
    await _drill()
    found = await call("find_item", query="violin")
    assert found["matches"] == [] and found["suggestions"] == []
    assert "Nothing recorded matches" in found["note"]


async def test_find_item_points_to_a_matching_place(as_workspace):
    await _drill()
    found = await call("find_item", query="garage")
    assert found["matching_places"][0]["where"] == "Garage"


# --- Adding and changing ---


async def test_add_item_uses_the_places_and_tags_there_are(session, workspace_id, as_workspace):
    await _drill(tags=["Tools"])
    # Different capitals, and only the bin named.
    added = await call("add_item", name="Hammer", bin="bin 3", tags=["tools", "TOOLS", ""])
    assert added["added"]["where"] == "Garage > Shelf > Bin 3"
    assert added["added"]["tags"] == ["Tools"]
    assert "places_created" not in added
    assert await _count(session, workspace_id, Location) == 3
    assert await _count(session, workspace_id, Tag) == 1


async def test_add_item_warns_about_duplicates_and_misspelled_places(as_workspace):
    first = await _drill()
    added = await call("add_item", name="cordless drills", area="Garge")
    assert added["possible_duplicates"] == [
        {"id": first["id"], "name": "Cordless drill", "place": "Garage > Shelf > Bin 3"}
    ]
    assert added["places_created"] == ["Garge"]
    assert 'looks like the existing "Garage"' in added["note"]


async def test_numbered_places_are_not_called_misspellings(as_workspace):
    await _drill()
    assert "note" not in await call("add_item", name="Saw", container="Shelf", bin="Bin 4")


async def test_an_ambiguous_place_is_refused_with_the_options(session, workspace_id, as_workspace):
    await call("add_item", name="A", area="Garage", container="Shelf")
    await call("add_item", name="B", area="Attic", container="Shelf")
    message = await refused("add_item", name="C", container="Shelf")
    assert "Garage > Shelf" in message and "Attic > Shelf" in message and "area" in message
    assert await _count(session, workspace_id, Item) == 2


async def test_a_new_bin_directly_in_an_area_is_refused(as_workspace):
    # The hierarchy has no such place, and the area would be silently dropped.
    message = await refused("add_item", name="C", area="Garage", bin="Drawer")
    assert "container" in message


@pytest.mark.parametrize(
    "arguments",
    [
        {"name": "  "},
        {"name": "X", "quantity": -1},
        {"name": "X", "cost": -5},
        {"name": "X", "url": "javascript:alert(1)"},
        {"name": "X" * 201},
    ],
)
async def test_add_item_refuses_bad_values(arguments, session, workspace_id, as_workspace):
    await refused("add_item", **arguments)
    assert await _count(session, workspace_id, Item) == 0


async def test_move_item(as_workspace):
    item = await _drill()
    # A new bin on its own goes in the container the item is already in.
    moved = await call("move_item", item_id=item["id"], bin="Bin 5")
    assert moved["moved"]["where"] == "Garage > Shelf > Bin 5"
    assert moved["moved_from"] == "Garage > Shelf > Bin 3"
    assert moved["places_created"] == ["Garage > Shelf > Bin 5"]
    # A new area doesn't drag the old shelf and bin along.
    assert (await call("move_item", item_id=item["id"], area="Attic"))["moved"]["where"] == "Attic"
    moved = await call("move_item", item_id=item["id"], container="Shelf")
    assert moved["moved"]["where"] == "Garage > Shelf"
    assert "area, container or bin" in await refused("move_item", item_id=item["id"])


async def test_moving_prefers_the_place_nearby(as_workspace):
    await call("add_item", name="A", area="Attic", container="Shelf", bin="Bin 5")
    await call("add_item", name="B", area="Garage", container="Shelf", bin="Bin 5")
    item = await _drill()
    moved = await call("move_item", item_id=item["id"], bin="Bin 5")
    assert moved["moved"]["where"] == "Garage > Shelf > Bin 5"


async def test_update_item_changes_only_what_is_passed(as_workspace):
    item = await _drill(tags=["tools"], description="Red")
    updated = (await call("update_item", item_id=item["id"], quantity=0))["updated"]
    assert (updated["quantity"], updated["description"], updated["tags"]) == (0, "Red", ["tools"])
    assert updated["where"] == item["where"]
    updated = (await call("update_item", item_id=item["id"], description="", tags=[]))["updated"]
    assert (updated["description"], updated["tags"]) == (None, [])
    assert "move_item" in await refused("update_item", item_id=item["id"])


async def test_remove_item(session, workspace_id, as_workspace):
    item = await _drill()
    assert (await call("remove_item", item_id=item["id"]))["removed"]["name"] == "Cordless drill"
    assert await _count(session, workspace_id, Item) == 0


async def test_check_out_and_in(as_workspace):
    item = await _drill()
    item_id = item["id"]
    assert "Garage > Shelf > Bin 3" in await refused("check_in_item", item_id=item_id)
    await call("check_out_item", item_id=item_id)
    assert "check_in_item" in await refused("check_out_item", item_id=item_id)
    out = await call("list_checked_out")
    assert out["total"] == 1 and out["items"][0]["where"].endswith("Belongs in Garage > Shelf > Bin 3")
    back = await call("check_in_item", item_id=item_id)
    assert back["checked_in"]["where"] == "Garage > Shelf > Bin 3"
    await call("check_out_item", item_id=item_id)
    back = await call("check_in_item", item_id=item_id, bin="Bin 4")
    assert back["checked_in"]["where"] == "Garage > Shelf > Bin 4"
    assert (await call("list_checked_out"))["total"] == 0


# --- Browsing ---


async def test_list_items_filters_and_pages(as_workspace):
    await _drill(tags=["Tools"])
    await call("add_item", name="Tent", area="Attic")
    await call("add_item", name="Loose change")
    assert (await call("list_items", location="garage"))["items"][0]["name"] == "Cordless drill"
    assert (await call("list_items", location="Garage > shelf", tag="tools"))["total"] == 1
    assert [i["name"] for i in (await call("list_items", not_put_away=True))["items"]] == ["Loose change"]
    first = await call("list_items", sort="name", limit=2)
    assert first["total"] == 3 and first["next_skip"] == 2
    last = await call("list_items", sort="name", limit=2, skip=2)
    assert [i["name"] for i in last["items"]] == ["Tent"] and "next_skip" not in last
    await refused("list_items", limit=101)
    assert "Garage" in await refused("list_items", location="Garrage")
    assert "Tools" in await refused("list_items", tag="tool")


async def test_get_item_gives_the_full_description(as_workspace):
    item = await _drill(description="x" * 500)
    assert len(item["description"]) < 250
    assert len((await call("get_item", item_id=item["id"]))["item"]["description"]) == 500


async def test_list_location(as_workspace):
    assert "empty" in (await call("list_location"))["note"]
    await _drill()
    await call("add_item", name="Tent", area="Attic", container="Shelf")
    await call("add_item", name="Loose change")

    overview = await call("list_location")
    assert [(p["name"], p["item_count"]) for p in overview["places"]] == [("Attic", 1), ("Garage", 1)]
    assert (overview["item_count"], overview["not_put_away_count"]) == (3, 1)

    garage = await call("list_location", name="garage")
    assert [p["where"] for p in garage["places_inside"]] == ["Garage > Shelf"]
    assert garage["items"][0]["where"] == "Garage > Shelf > Bin 3"

    shelves = await call("list_location", name="Shelf")
    assert shelves["ambiguous"] is True
    assert [c["where"] for c in shelves["candidates"]] == ["Attic > Shelf", "Garage > Shelf"]
    chosen = await call("list_location", location_id=shelves["candidates"][1]["location_id"])
    assert chosen["place"]["where"] == "Garage > Shelf"
    assert (await call("list_location", name="Attic > Shelf"))["items_total"] == 1

    assert '"Garage" (location_id=' in await refused("list_location", name="Garge")


async def test_list_tags(as_workspace):
    await _drill(tags=["tools", "power"])
    assert (await call("list_tags"))["tags"] == [
        {"name": "power", "item_count": 1},
        {"name": "tools", "item_count": 1},
    ]


# --- bulk_import ---

ROWS = [
    {"name": "Hammer", "area": "Garage", "container": "Bench", "bin": "Drawer", "tags": ["tools"]},
    {"name": "AA batteries", "quantity": "12", "cost": "0.5", "area": "garage", "tags": "power; Tools"},
    {"name": "Tent", "area": "Attic", "description": None, "url": ""},
]


async def test_bulk_import(session, workspace_id, as_workspace):
    done = await call("bulk_import", items=ROWS)
    assert done["created"] == 3
    assert done["places_created"] == ["Garage", "Garage > Bench", "Garage > Bench > Drawer", "Attic"]
    assert [i["where"] for i in done["items"]] == ["Garage > Bench > Drawer", "Garage", "Attic"]
    batteries = (await call("get_item", item_id=done["items"][1]["id"]))["item"]
    assert (batteries["quantity"], batteries["cost"], sorted(batteries["tags"])) == (12, 0.5, ["power", "tools"])
    assert await _count(session, workspace_id, Item) == 3


async def test_bulk_import_dry_run_saves_nothing(session, workspace_id, as_workspace):
    plan = await call("bulk_import", items=ROWS, dry_run=True)
    assert plan["would_create"] == 3 and "created" not in plan
    assert len(plan["places_created"]) == 4
    for model in (Item, Location, Tag):
        assert await _count(session, workspace_id, model) == 0


async def test_bulk_import_reports_every_bad_row_and_saves_nothing(session, workspace_id, as_workspace):
    bad = [
        {"name": "Fine", "area": "Garage"},
        {"area": "Garage"},
        {"name": "Lamp", "quantity": "lots"},
        {"name": "Mug", "location": "Kitchen"},
        {"name": "Link", "url": "javascript:alert(1)"},
        "Just a string",
        {"name": "Peg", "area": "Garage", "bin": "Tray"},
    ]
    message = await refused("bulk_import", items=bad)
    assert "Row 1:" not in message
    for number, hint in [(2, "name is required"), (3, "quantity"), (4, '"location" is not a field'), (5, "url")]:
        assert any(f"Row {number}:" in line and hint in line for line in message.splitlines()), message
    assert "Row 6:" in message and "Row 7:" in message
    for model in (Item, Location):
        assert await _count(session, workspace_id, model) == 0


async def test_bulk_import_rolls_back_when_saving_fails_part_way(
    session, workspace_id, as_workspace, monkeypatch
):
    """An unclaimed inventory can reach its limit half way through."""
    real, calls = items_service.create_item, []

    async def capped(*args, **kwargs):
        calls.append(1)
        if len(calls) == 3:
            raise KeylessError("This inventory is full.")
        return await real(*args, **kwargs)

    monkeypatch.setattr(items_service, "create_item", capped)
    for dry_run in (False, True):
        calls.clear()
        message = await refused("bulk_import", items=ROWS, dry_run=dry_run)
        assert "Row 3: This inventory is full." in message
        for model in (Item, Location, Tag):
            assert await _count(session, workspace_id, model) == 0


async def test_bulk_import_duplicates(session, workspace_id, as_workspace):
    await _drill()
    rows = [
        {"name": "cordless drills", "area": "Shed"},
        {"name": "Saw", "area": "Garage"},
        {"name": "Saw", "area": "Garage"},
        {"name": "Saw", "area": "Attic"},
    ]
    skipped = await call("bulk_import", items=rows, skip_duplicates=True)
    assert (skipped["created"], skipped["skipped"]) == (2, 2)
    assert [d["row"] for d in skipped["duplicates"]] == [1, 3]
    assert skipped["duplicates"][0]["existing"][0]["name"] == "Cordless drill"
    assert skipped["duplicates"][1]["same_as_row"] == 2
    assert skipped["places_created"] == ["Attic"]

    warned = await call("bulk_import", items=rows)
    assert warned["created"] == 4 and len(warned["duplicates"]) == 4
    assert await _count(session, workspace_id, Item) == 7


async def test_bulk_import_size_limits(session, workspace_id, as_workspace):
    assert "200" in await refused("bulk_import", items=[{"name": f"Thing {i}"} for i in range(201)])
    assert "empty" in await refused("bulk_import", items=[])
    assert await _count(session, workspace_id, Item) == 0
    done = await call("bulk_import", items=[{"name": f"Thing {i}", "area": "Garage"} for i in range(200)])
    assert done["created"] == 200


async def test_stdio_has_full_access_to_the_sole_workspace(workspace_id):
    assert (await call("add_item", name="Mug"))["added"]["name"] == "Mug"


async def test_brand_serial_number_and_dates(as_workspace):
    details = {
        "brand": "Sony", "model": "WH-1000XM5", "serial_number": "S01-77", "purchase_date": "2026-05-31",
        "warranty_until": "2028-05-31",
    }  # fmt: skip
    item = await _drill(**details)
    full = (await call("get_item", item_id=item["id"]))
    full = full.get("item", full)
    assert {k: full[k] for k in details} == details
    assert (await call("find_item", query="wh-1000xm5"))["matches"][0]["id"] == item["id"]

    updated = (await call("update_item", item_id=item["id"], brand="", warranty_until=""))["updated"]
    assert (updated["brand"], updated["warranty_until"], updated["model"]) == (None, None, "WH-1000XM5")
    assert "2026-05-31" in await refused("update_item", item_id=item["id"], purchase_date="May 2026")

    await call("bulk_import", items=[{"name": "Radio", "purchase_date": "2020-02-29", "brand": ""}])
    assert "Row 1: purchase_date" in await refused("bulk_import", items=[{"name": "x", "purchase_date": "2021-02-29"}])
