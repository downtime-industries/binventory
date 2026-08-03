import pytest

from app.schemas import ItemCreate, ItemUpdate
from app.services import items as items_service
from app.services import locations as locations_service
from app.services import tags as tags_service
from app.services.items import ItemError


async def test_create_item_reuses_existing_tags(session, workspace_id):
    item1 = await items_service.create_item(
        session, workspace_id, ItemCreate(name="Hammer", area="Garage", tags=["tools", "hardware"])
    )
    item2 = await items_service.create_item(
        session, workspace_id, ItemCreate(name="Wrench", area="Garage", tags=["tools"])
    )

    tools_tag_ids = {t.id for t in item1.tags if t.name == "tools"}
    assert tools_tag_ids == {t.id for t in item2.tags if t.name == "tools"}

    all_tags = await tags_service.list_tags(session, workspace_id)
    tools = next(t for t in all_tags if t.name == "tools")
    assert tools.item_count == 2


async def test_get_item_not_found_returns_none(session, workspace_id):
    assert await items_service.get_item(session, workspace_id, 999) is None


async def test_update_item_move_bin_only_preserves_area_and_container(session, workspace_id):
    item = await items_service.create_item(
        session, workspace_id, ItemCreate(name="Hammer", area="Garage", container="Shelf A", bin="Bin 1")
    )

    updated = await items_service.update_item(session, workspace_id, item.id, ItemUpdate(bin="Bin 2"))

    assert updated.location.area.name == "Garage"
    assert updated.location.container.name == "Shelf A"
    assert updated.location.bin.name == "Bin 2"


async def test_update_item_clears_tags_when_given_empty_list(session, workspace_id):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer", tags=["tools"]))
    updated = await items_service.update_item(session, workspace_id, item.id, ItemUpdate(tags=[]))
    assert updated.tags == []


async def test_delete_item(session, workspace_id):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer"))
    assert await items_service.delete_item(session, workspace_id, item.id) is True
    assert await items_service.get_item(session, workspace_id, item.id) is None
    assert await items_service.delete_item(session, workspace_id, item.id) is False


async def test_full_text_search_matches_name_and_description(session, workspace_id):
    await items_service.create_item(
        session, workspace_id, ItemCreate(name="Hammer", description="Claw hammer for framing")
    )
    await items_service.create_item(session, workspace_id, ItemCreate(name="Screwdriver"))

    found, total = await items_service.list_items(session, workspace_id, search="hammer")
    assert total == 1
    assert found[0].name == "Hammer"


async def test_search_matches_location_and_tag_names_too(session, workspace_id):
    await items_service.create_item(session, workspace_id, ItemCreate(name="Widget", area="Garage"))
    await items_service.create_item(session, workspace_id, ItemCreate(name="Gadget", tags=["garagesale"]))
    await items_service.create_item(session, workspace_id, ItemCreate(name="Unrelated"))

    found, total = await items_service.list_items(session, workspace_id, search="garage")
    names = {i.name for i in found}
    assert names == {"Widget", "Gadget"}
    assert total == 2


async def test_list_items_filtered_by_location_id_is_recursive(session, workspace_id):
    await items_service.create_item(
        session, workspace_id, ItemCreate(name="Hammer", area="Garage", container="Shelf A", bin="Bin 1")
    )
    await items_service.create_item(
        session, workspace_id, ItemCreate(name="Screwdriver", area="Garage", container="Toolbox")
    )
    await items_service.create_item(session, workspace_id, ItemCreate(name="Elsewhere", area="Basement"))

    areas = await locations_service.list_locations(session, workspace_id)
    garage = next(a for a in areas if a.name == "Garage")

    found, total = await items_service.list_items(session, workspace_id, location_id=garage.id)
    assert total == 2
    assert {i.name for i in found} == {"Hammer", "Screwdriver"}


async def test_list_items_filtered_by_tag(session, workspace_id):
    await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer", tags=["tools"]))
    await items_service.create_item(session, workspace_id, ItemCreate(name="Bread"))

    found, total = await items_service.list_items(session, workspace_id, tag="tools")
    assert total == 1
    assert found[0].name == "Hammer"


async def test_check_out_item_unassigns_location_and_remembers_it(session, workspace_id):
    item = await items_service.create_item(
        session, workspace_id, ItemCreate(name="Drill", area="Garage", container="Shelf A", bin="Bin 1")
    )

    checked_out = await items_service.check_out_item(session, workspace_id, item.id)

    assert checked_out.location is None
    assert checked_out.checked_out_at is not None
    assert checked_out.checked_out_from.area.name == "Garage"
    assert checked_out.checked_out_from.container.name == "Shelf A"
    assert checked_out.checked_out_from.bin.name == "Bin 1"

    fetched = await items_service.get_item(session, workspace_id, item.id)
    assert fetched.location is None
    assert fetched.checked_out_from.bin.name == "Bin 1"


async def test_check_out_item_twice_raises(session, workspace_id):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Drill", area="Garage"))
    await items_service.check_out_item(session, workspace_id, item.id)

    with pytest.raises(ItemError):
        await items_service.check_out_item(session, workspace_id, item.id)


async def test_check_out_item_not_found_returns_none(session, workspace_id):
    assert await items_service.check_out_item(session, workspace_id, 999) is None


async def test_check_in_item_defaults_to_original_location(session, workspace_id):
    item = await items_service.create_item(
        session, workspace_id, ItemCreate(name="Drill", area="Garage", container="Shelf A", bin="Bin 1")
    )
    await items_service.check_out_item(session, workspace_id, item.id)

    checked_in = await items_service.check_in_item(session, workspace_id, item.id)

    assert checked_in.checked_out_at is None
    assert checked_in.checked_out_from is None
    assert checked_in.location.area.name == "Garage"
    assert checked_in.location.container.name == "Shelf A"
    assert checked_in.location.bin.name == "Bin 1"


async def test_check_in_item_bin_only_keeps_original_area_and_container(session, workspace_id):
    item = await items_service.create_item(
        session, workspace_id, ItemCreate(name="Drill", area="Garage", container="Shelf A", bin="Bin 1")
    )
    await items_service.check_out_item(session, workspace_id, item.id)

    checked_in = await items_service.check_in_item(session, workspace_id, item.id, bin="Bin 2")

    assert checked_in.location.area.name == "Garage"
    assert checked_in.location.container.name == "Shelf A"
    assert checked_in.location.bin.name == "Bin 2"


async def test_check_in_item_can_move_to_a_different_location_entirely(session, workspace_id):
    item = await items_service.create_item(
        session, workspace_id, ItemCreate(name="Drill", area="Garage", container="Shelf A", bin="Bin 1")
    )
    await items_service.check_out_item(session, workspace_id, item.id)

    checked_in = await items_service.check_in_item(
        session, workspace_id, item.id, area="Basement", container="Bin Rack", bin="Bin 9"
    )

    assert checked_in.location.area.name == "Basement"
    assert checked_in.location.container.name == "Bin Rack"
    assert checked_in.location.bin.name == "Bin 9"


async def test_check_in_item_not_checked_out_raises(session, workspace_id):
    item = await items_service.create_item(session, workspace_id, ItemCreate(name="Drill", area="Garage"))

    with pytest.raises(ItemError):
        await items_service.check_in_item(session, workspace_id, item.id)


async def test_check_in_item_not_found_returns_none(session, workspace_id):
    assert await items_service.check_in_item(session, workspace_id, 999) is None


async def test_list_checked_out_items_only_includes_checked_out(session, workspace_id):
    checked_out_item = await items_service.create_item(
        session, workspace_id, ItemCreate(name="Drill", area="Garage")
    )
    await items_service.create_item(session, workspace_id, ItemCreate(name="Hammer", area="Garage"))
    await items_service.check_out_item(session, workspace_id, checked_out_item.id)

    checked_out = await items_service.list_checked_out_items(session, workspace_id)

    assert [i.name for i in checked_out] == ["Drill"]


async def test_update_item_location_implicitly_checks_in(session, workspace_id):
    item = await items_service.create_item(
        session, workspace_id, ItemCreate(name="Drill", area="Garage", container="Shelf A", bin="Bin 1")
    )
    await items_service.check_out_item(session, workspace_id, item.id)

    updated = await items_service.update_item(session, workspace_id, item.id, ItemUpdate(bin="Bin 3"))

    assert updated.checked_out_at is None
    assert updated.checked_out_from is None
    assert updated.location.area.name == "Garage"
    assert updated.location.container.name == "Shelf A"
    assert updated.location.bin.name == "Bin 3"
