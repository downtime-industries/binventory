from app.schemas import ItemCreate
from app.services import items as items_service
from app.services import tags as tags_service


async def test_get_tag_detail_aggregates_locations_and_totals(session, workspace_id):
    await items_service.create_item(
        session,
        workspace_id,
        ItemCreate(name="Hammer", area="Garage", container="Shelf A", bin="Bin 1", quantity=2, tags=["tools"]),
    )
    await items_service.create_item(
        session,
        workspace_id,
        ItemCreate(name="Screwdriver", area="Garage", container="Toolbox", quantity=1, tags=["tools"]),
    )
    await items_service.create_item(session, workspace_id, ItemCreate(name="Bread", quantity=1))

    detail = await tags_service.get_tag_detail(session, workspace_id, "tools")
    assert detail.item_count == 2
    assert detail.total_quantity == 3
    assert {a.name for a in detail.areas} == {"Garage"}
    assert {c.name for c in detail.containers} == {"Shelf A", "Toolbox"}
    assert {b.name for b in detail.bins} == {"Bin 1"}


async def test_get_tag_detail_not_found_returns_none(session, workspace_id):
    assert await tags_service.get_tag_detail(session, workspace_id, "nonexistent") is None


async def test_list_tags_orders_by_name_and_reports_counts(session, workspace_id):
    await items_service.create_item(session, workspace_id, ItemCreate(name="A", tags=["zebra", "apple"]))
    await items_service.create_item(session, workspace_id, ItemCreate(name="B", tags=["apple"]))

    tags = await tags_service.list_tags(session, workspace_id)
    names = [t.name for t in tags]
    assert names == sorted(names)

    apple = next(t for t in tags if t.name == "apple")
    assert apple.item_count == 2
