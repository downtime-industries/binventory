"""Covers what the dashboard and items list rely on: workspace totals, the
unplaced filter, sorting, and partial-word name search."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.auth.oauth import get_current_user
from app.database import get_session
from app.main import app
from app.schemas import ItemCreate, ItemSort
from app.services import items as items_service


async def _seed(session, workspace_id):
    drill = await items_service.create_item(
        session, workspace_id, ItemCreate(name="drill", area="Garage", quantity=1, cost=90)
    )
    await items_service.create_item(
        session, workspace_id, ItemCreate(name="Raspberry Pi (16GB)", area="Office", quantity=4, cost=125)
    )
    await items_service.create_item(session, workspace_id, ItemCreate(name="Tape", quantity=10))
    await items_service.check_out_item(session, workspace_id, drill.id)


async def test_stats_empty_workspace(session, workspace_id):
    stats = await items_service.get_inventory_stats(session, workspace_id)
    assert stats.model_dump() == {
        "item_count": 0,
        "total_quantity": 0,
        "total_value": 0,
        "checked_out_count": 0,
        "unplaced_count": 0,
    }


async def test_stats_totals_and_isolation(session, workspace_id, other_workspace_id):
    await _seed(session, workspace_id)
    await items_service.create_item(session, other_workspace_id, ItemCreate(name="theirs", quantity=99, cost=99))

    stats = await items_service.get_inventory_stats(session, workspace_id)
    assert stats.item_count == 3
    assert stats.total_quantity == 15
    assert stats.total_value == 590
    assert stats.checked_out_count == 1
    # The checked-out drill has no location either, but isn't "unplaced".
    assert stats.unplaced_count == 1


async def test_unplaced_filter_excludes_checked_out(session, workspace_id):
    await _seed(session, workspace_id)
    items, total = await items_service.list_items(session, workspace_id, unplaced=True)
    assert total == 1
    assert [i.name for i in items] == ["Tape"]


@pytest.mark.parametrize(
    "sort,expected",
    [
        (ItemSort.newest, ["Tape", "Raspberry Pi (16GB)", "drill"]),
        (ItemSort.name, ["drill", "Raspberry Pi (16GB)", "Tape"]),
        (ItemSort.quantity, ["Tape", "Raspberry Pi (16GB)", "drill"]),
        (ItemSort.value, ["Raspberry Pi (16GB)", "drill", "Tape"]),
    ],
)
async def test_sort(session, workspace_id, sort, expected):
    await _seed(session, workspace_id)
    items, _ = await items_service.list_items(session, workspace_id, sort=sort)
    assert [i.name for i in items] == expected


@pytest.mark.parametrize("query", ["rasp", "Raspberry Pi (16GB)"])
async def test_search_matches_partial_and_punctuated_names(session, workspace_id, other_workspace_id, query):
    await _seed(session, workspace_id)
    await items_service.create_item(session, other_workspace_id, ItemCreate(name="Raspberry Pi (16GB)"))

    _, total = await items_service.list_items(session, workspace_id, search=query)
    assert total == 1
    suggestions = await items_service.search_autocomplete(session, workspace_id, query)
    assert suggestions["items"] == ["Raspberry Pi (16GB)"]


async def test_stats_route(session, workspace_id):
    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.get("/api/stats")).status_code == 401
            app.dependency_overrides[get_current_user] = lambda: "alice"
            resp = await client.get("/api/stats")
            assert resp.status_code == 200
            assert resp.json()["item_count"] == 0
    finally:
        app.dependency_overrides.clear()
