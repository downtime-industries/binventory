"""Proves workspace isolation is enforced at the service layer - the layer
shared by REST routes and MCP tools, so proving it here covers both callers
by construction. See test_workspace_routes.py for the route-layer test that
`get_current_workspace` itself (never trusting a client-supplied workspace
id) behaves correctly end-to-end.

For every workspace-owned resource, workspace B must not be able to
list/read/update/delete/search something created in workspace A, and a
cross-workspace lookup must be indistinguishable from "doesn't exist".
"""

from app.models import LocationType
from app.schemas import ItemCreate, ItemUpdate
from app.services import items as items_service
from app.services import locations as locations_service
from app.services import tags as tags_service


async def _seed(session, workspace_id):
    item = await items_service.create_item(
        session,
        workspace_id,
        ItemCreate(name="Hammer", area="Garage", container="Shelf A", bin="Bin 1", quantity=2, tags=["tools"]),
    )
    areas = await locations_service.list_locations(session, workspace_id, type=LocationType.area)
    garage = next(a for a in areas if a.name == "Garage")
    return item, garage


async def test_items_are_workspace_isolated(session, workspace_id, other_workspace_id):
    item, _ = await _seed(session, workspace_id)

    assert await items_service.get_item(session, other_workspace_id, item.id) is None

    found, total = await items_service.list_items(session, other_workspace_id)
    assert total == 0
    assert found == []

    assert (
        await items_service.update_item(session, other_workspace_id, item.id, ItemUpdate(name="Stolen"))
        is None
    )
    assert await items_service.delete_item(session, other_workspace_id, item.id) is False

    # The item is untouched from its own workspace's perspective.
    still_there = await items_service.get_item(session, workspace_id, item.id)
    assert still_there is not None
    assert still_there.name == "Hammer"


async def test_search_never_returns_another_workspaces_items(session, workspace_id, other_workspace_id):
    await _seed(session, workspace_id)
    await items_service.create_item(session, other_workspace_id, ItemCreate(name="Unrelated"))

    # Full-text match.
    found, total = await items_service.list_items(session, other_workspace_id, search="hammer")
    assert total == 0
    assert found == []

    # Location-name match (Garage belongs to the other workspace).
    found, total = await items_service.list_items(session, other_workspace_id, search="garage")
    assert total == 0

    # Tag-name match.
    found, total = await items_service.list_items(session, other_workspace_id, search="tools")
    assert total == 0


async def test_search_autocomplete_never_returns_another_workspaces_data(session, workspace_id, other_workspace_id):
    await _seed(session, workspace_id)

    result = await items_service.search_autocomplete(session, other_workspace_id, "garage")
    assert result["areas"] == []
    assert result["items"] == []

    result = await items_service.search_autocomplete(session, other_workspace_id, "hammer")
    assert result["items"] == []


async def test_tag_filter_does_not_match_another_workspaces_tag_of_the_same_name(
    session, workspace_id, other_workspace_id
):
    await _seed(session, workspace_id)  # tag "tools" in workspace_id
    await items_service.create_item(session, other_workspace_id, ItemCreate(name="Drill", tags=["tools"]))

    # "tools" exists in both workspaces as distinct rows - filtering from
    # other_workspace_id must only ever see its own tag/item.
    found, total = await items_service.list_items(session, other_workspace_id, tag="tools")
    assert total == 1
    assert found[0].name == "Drill"


async def test_locations_are_workspace_isolated(session, workspace_id, other_workspace_id):
    _, garage = await _seed(session, workspace_id)

    assert await locations_service.get_location(session, other_workspace_id, garage.id) is None
    assert await locations_service.get_location_detail(session, other_workspace_id, garage.id) is None

    listed = await locations_service.list_locations(session, other_workspace_id)
    assert listed == []

    assert (
        await locations_service.update_location(session, other_workspace_id, garage.id, name="Stolen")
        is None
    )
    assert await locations_service.delete_location(session, other_workspace_id, garage.id) is False

    # Untouched from its own workspace's perspective.
    still_there = await locations_service.get_location(session, workspace_id, garage.id)
    assert still_there is not None
    assert still_there.name == "Garage"


async def test_location_descendant_queries_do_not_cross_workspaces(session, workspace_id, other_workspace_id):
    _, garage = await _seed(session, workspace_id)

    # A descendant/stats lookup rooted at another workspace's location id
    # must come back empty, not raise or leak counts.
    descendant_ids = await locations_service.get_descendant_ids(session, other_workspace_id, garage.id)
    assert descendant_ids == []

    stats = await locations_service.get_stats_for_ids(session, other_workspace_id, [garage.id])
    assert stats == {}


async def test_create_location_rejects_parent_from_another_workspace(session, workspace_id, other_workspace_id):
    _, garage = await _seed(session, workspace_id)

    from app.services.locations import LocationError
    import pytest

    with pytest.raises(LocationError):
        await locations_service.create_location(
            session, other_workspace_id, "Shelf B", LocationType.container, garage.id
        )


async def test_tags_are_workspace_isolated(session, workspace_id, other_workspace_id):
    await _seed(session, workspace_id)

    assert await tags_service.get_tag_by_name(session, other_workspace_id, "tools") is None
    assert await tags_service.get_tag_detail(session, other_workspace_id, "tools") is None
    assert await tags_service.list_tags(session, other_workspace_id) == []
