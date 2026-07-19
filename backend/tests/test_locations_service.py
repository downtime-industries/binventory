import pytest

from app.models import LocationType
from app.services import locations as locations_service
from app.services.locations import LocationError


async def test_get_or_create_location_dedupes_by_parent_type_name(session, workspace_id):
    a = await locations_service.get_or_create_location(session, workspace_id, "Garage", LocationType.area, None)
    b = await locations_service.get_or_create_location(session, workspace_id, "Garage", LocationType.area, None)
    assert a.id == b.id


async def test_same_name_allowed_under_different_parents(session, workspace_id):
    garage = await locations_service.get_or_create_location(session, workspace_id, "Garage", LocationType.area, None)
    shed = await locations_service.get_or_create_location(session, workspace_id, "Shed", LocationType.area, None)

    shelf_in_garage = await locations_service.get_or_create_location(
        session, workspace_id, "Shelf A", LocationType.container, garage.id
    )
    shelf_in_shed = await locations_service.get_or_create_location(
        session, workspace_id, "Shelf A", LocationType.container, shed.id
    )

    assert shelf_in_garage.id != shelf_in_shed.id


async def test_resolve_location_chain_creates_missing_levels(session, workspace_id):
    location = await locations_service.resolve_location_chain(
        session, workspace_id, "Garage", "Shelf A", "Bin 1"
    )
    assert location is not None
    assert location.type == LocationType.bin

    breadcrumb = await locations_service.get_breadcrumb(session, location)
    assert breadcrumb.area.name == "Garage"
    assert breadcrumb.container.name == "Shelf A"
    assert breadcrumb.bin.name == "Bin 1"


async def test_resolve_location_chain_allows_partial_levels(session, workspace_id):
    location = await locations_service.resolve_location_chain(session, workspace_id, "Basement", None, None)
    breadcrumb = await locations_service.get_breadcrumb(session, location)
    assert breadcrumb.area.name == "Basement"
    assert breadcrumb.container is None
    assert breadcrumb.bin is None


async def test_create_location_rejects_invalid_nesting(session, workspace_id):
    area = await locations_service.create_location(session, workspace_id, "Garage", LocationType.area, None)
    with pytest.raises(LocationError):
        await locations_service.create_location(session, workspace_id, "BadBin", LocationType.bin, area.id)


async def test_update_location_rename_propagates_via_shared_row(session, workspace_id):
    area = await locations_service.create_location(session, workspace_id, "Garage", LocationType.area, None)
    renamed = await locations_service.update_location(session, workspace_id, area.id, name="Garage Left")
    assert renamed.name == "Garage Left"

    fetched = await locations_service.get_location(session, workspace_id, area.id)
    assert fetched.name == "Garage Left"


async def test_update_location_omitting_parent_id_leaves_it_unchanged(session, workspace_id):
    area = await locations_service.create_location(session, workspace_id, "Garage", LocationType.area, None)
    container = await locations_service.create_location(
        session, workspace_id, "Shelf", LocationType.container, area.id
    )

    updated = await locations_service.update_location(session, workspace_id, container.id, name="Shelf Renamed")
    assert updated.parent_id == area.id


async def test_update_location_explicit_none_moves_to_root(session, workspace_id):
    area = await locations_service.create_location(session, workspace_id, "Garage", LocationType.area, None)
    container = await locations_service.create_location(
        session, workspace_id, "Shelf", LocationType.container, area.id
    )

    updated = await locations_service.update_location(session, workspace_id, container.id, parent_id=None)
    assert updated.parent_id is None


async def test_update_location_rejects_moving_under_own_descendant(session, workspace_id):
    area = await locations_service.create_location(session, workspace_id, "Garage", LocationType.area, None)
    container = await locations_service.create_location(
        session, workspace_id, "Shelf", LocationType.container, area.id
    )

    with pytest.raises(LocationError):
        await locations_service.update_location(session, workspace_id, area.id, parent_id=container.id)


async def test_recursive_stats_include_all_descendants(session, workspace_id):
    from app.schemas import ItemCreate
    from app.services import items as items_service

    await items_service.create_item(
        session,
        workspace_id,
        ItemCreate(name="Hammer", area="Garage", container="Shelf A", bin="Bin 1", quantity=2),
    )
    await items_service.create_item(
        session, workspace_id, ItemCreate(name="Screwdriver", area="Garage", container="Toolbox", quantity=1)
    )

    areas = await locations_service.list_locations(session, workspace_id, type=LocationType.area)
    garage = next(a for a in areas if a.name == "Garage")

    assert garage.item_count == 2
    assert garage.total_quantity == 3


async def test_delete_location_cascades_children_and_nulls_item_location(session, workspace_id):
    from app.schemas import ItemCreate
    from app.services import items as items_service

    item = await items_service.create_item(
        session,
        workspace_id,
        ItemCreate(name="Hammer", area="Garage", container="Shelf A", bin="Bin 1", quantity=1),
    )

    areas = await locations_service.list_locations(session, workspace_id, type=LocationType.area)
    garage = next(a for a in areas if a.name == "Garage")
    containers = await locations_service.list_locations(
        session, workspace_id, type=LocationType.container, parent_id=garage.id
    )
    shelf = containers[0]

    deleted = await locations_service.delete_location(session, workspace_id, shelf.id)
    assert deleted is True

    bins = await locations_service.list_locations(session, workspace_id, type=LocationType.bin)
    assert bins == []

    refreshed_item = await items_service.get_item(session, workspace_id, item.id)
    assert refreshed_item.location is None
