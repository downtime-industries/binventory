"""Search with Relevan, against a stand-in that is as strict as its API: it
refuses fields that aren't mapped, bad ids, and feedback on unknown results."""

import asyncio
import json
import re
from datetime import datetime, timedelta

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import mcp_server
from app.core import config
from app.database import get_session
from app.main import app
from app.models import Item, MCPCredentialScope, SearchDocument, SearchQuery, Workspace
from app.schemas import ItemCreate, ItemSort, ItemUpdate
from app.services import item_search, items, locations, mcp_credentials, relevan, search, search_index

KINDS = {"text": str, "id": str, "number": (int, float), "date": str, "boolean": bool, "array": list}


class FakeRelevan:
    def __init__(self):
        self.mapping = None
        self.documents: dict[str, dict] = {}
        self.searches, self.feedback, self.puts = [], [], []
        self.results: dict[str, list[str]] = {}
        self.down = False
        self.order = None  # ids to return, whatever the query
        self.refuse = None  # a name no document may have

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            return httpx.Response(503, json={"message": "down"})
        assert request.headers["x-api-key"] == "test-key"
        path, method = request.url.path, request.method
        body = json.loads(request.content) if request.content else None
        if path == "/v1/organizations":
            return httpx.Response(200, json=[{"id": "1", "slug": "acme", "name": "Acme"}])
        root = "/v1/acme/indexes"
        if (method, path) == ("POST", root):
            self.mapping = []
            return httpx.Response(201, json={})
        assert path.startswith(f"{root}/items-test")
        if self.mapping is None:
            return httpx.Response(404, json={"message": "no index"})
        action = path.removeprefix(f"{root}/items-test")
        if action == "":
            return httpx.Response(200, json={})
        if action == "/mappings":
            if method == "POST":
                revision = {"revision": len(self.mapping) + 1, "relevanMapping": body}
                self.mapping.append({**revision, "deployment": {"status": "succeeded"}})
            return httpx.Response(200, json=self.mapping)
        if action == "/documents/_bulk":
            return self._put(body["documents"])
        if method == "DELETE":
            found = self.documents.pop(action.removeprefix("/documents/"), None)
            return httpx.Response(200 if found else 404, json={})
        if action == "/search":
            return self._search(body)
        if action == "/feedback":
            shown = self.results.get(body["queryId"], [])
            if body["objectId"] not in shown or shown.index(body["objectId"]) != body["position"]:
                return httpx.Response(400, json={"message": "not a result"})
            self.feedback.append(body)
            return httpx.Response(202, json={"message": "ok"})
        raise AssertionError(f"unexpected {method} {path}")

    def _put(self, documents):
        fields = self.mapping[-1]["relevanMapping"]["fields"]
        assert 1 <= len(documents) <= 1000
        for d in documents:
            assert re.fullmatch(r"[A-Za-z0-9_.:-]+", d["id"])
            for name, value in d["content"].items():
                assert isinstance(value, KINDS[fields[name]["kind"]]), name
            if d["content"]["name"] == self.refuse:
                return httpx.Response(400, json={"message": "bad document", "errors": []})
        self.puts.append([d["id"] for d in documents])
        self.documents.update({d["id"]: d["content"] for d in documents})
        return httpx.Response(202, json={"accepted": len(documents), "documentIds": []})

    def _search(self, body):
        self.searches.append(body)
        [only] = body["filters"]
        assert only["field"] == "workspace_id" and body["size"] <= 100 and body.get("from", 0) <= 500
        terms = body["query"].lower().split()
        if self.order is not None:
            hits = self.order
        else:
            text = ("name", "description", "also_called", "brand", "model", "tag_words", "place")
            hits = [
                id
                for id, d in self.documents.items()
                if d["workspace_id"] == only["value"]
                and any(t in " ".join(str(d.get(f, "")) for f in text).lower() for t in terms)
            ]
        page = hits[body.get("from", 0) :][: body["size"]]
        query_id = f"q{len(self.searches)}"
        self.results[query_id] = page
        return httpx.Response(
            200,
            json={
                "results": [
                    {"id": i, "document": {f: self.documents.get(i, {}).get(f) for f in body["fields"]}} for i in page
                ],
                "searchContext": {
                    "queryId": query_id,
                    "sessionId": body.get("sessionId") or f"s{len(self.searches)}",
                    "totalHits": len(hits),
                },
                "took": 1,
            },
        )


@pytest.fixture
async def fake(monkeypatch):
    fake = FakeRelevan()
    monkeypatch.setattr(config, "RELEVAN_API_KEY", "test-key")
    monkeypatch.setattr(config, "RELEVAN_INDEX", "items-test")
    monkeypatch.setattr(relevan, "_client", httpx.AsyncClient(transport=httpx.MockTransport(fake.handle)))
    monkeypatch.setattr(relevan, "_org", None)
    monkeypatch.setattr(relevan, "_resting_until", 0.0)
    yield fake
    await relevan.close()


@pytest.fixture
def factory(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
async def synced(fake, factory):
    await search_index.sweep(factory)

    async def sync():
        while await search_index.send_waiting(factory):
            pass

    return sync


async def _reported():
    await asyncio.gather(*item_search._sending)


async def _add(session, workspace_id, name, **more):
    return await items.create_item(session, workspace_id, ItemCreate(name=name, **more))


# --- The index ---


async def test_an_item_is_sent_with_its_signals_and_nothing_private(session, workspace_id, fake, synced):
    item = await _add(
        session, workspace_id, "HDMI cable", description="6ft", tags=["tv", "av gear"], area="Garage", container="Shelf",
        quantity=3, cost=19.5, serial_number="SN-SECRET", url="https://example.com/secret", brand="Belkin",
    )  # fmt: skip
    await items.check_out_item(
        session, workspace_id, item.id, borrower=items.lending.Borrower(name="Sam Secret"), quantity=1
    )
    await synced()
    document = fake.documents[f"item-{item.id}"]
    assert document["workspace_id"] == str(workspace_id)
    assert document["place"] == "Garage > Shelf" and document["area"] == "Garage"
    assert document["tags"] == ["av gear", "tv"] and document["tag_words"] == "av gear, tv"
    assert {"cord", "lead", "television"} <= set(document["also_called"].split())
    assert (document["available"], document["checkouts_90d"], document["checked_out"]) == (2, 1, False)
    assert document["last_checked_out_at"] and document["has_photo"] is False
    assert "secret" not in json.dumps(document).lower() and "19.5" not in json.dumps(document)


async def test_what_was_there_before_is_sent_and_only_once(session, workspace_id, fake, factory, monkeypatch):
    monkeypatch.setattr(config, "RELEVAN_API_KEY", "")
    for n in range(3):
        await _add(session, workspace_id, f"Thing {n}")
    assert (await session.scalars(select(SearchDocument))).all() == []

    monkeypatch.setattr(config, "RELEVAN_API_KEY", "test-key")
    for _ in range(2):
        await search_index.sweep(factory)
        assert await search_index.send_waiting(factory) == 3
    assert len(fake.puts) == 1 and len(fake.documents) == 3
    assert len(fake.mapping) == 1

    fake.mapping, fake.documents = None, {}  # someone deleted the index
    await search_index.sweep(factory)
    await search_index.send_waiting(factory)
    assert len(fake.documents) == 3


async def test_changes_reach_the_index(session, workspace_id, fake, synced):
    item = await _add(session, workspace_id, "Tent", area="Attic", bin=None, container="Trunk")
    await synced()
    await items.update_item(session, workspace_id, item.id, ItemUpdate(name="Big tent"))
    attic = item.location.area.id
    await locations.update_location(session, workspace_id, attic, name="Loft")
    await synced()
    document = fake.documents[f"item-{item.id}"]
    assert document["name"] == "Big tent" and document["place"] == "Loft > Trunk"
    await locations.delete_location(session, workspace_id, attic)
    await synced()
    assert "place" not in fake.documents[f"item-{item.id}"]


async def test_whatever_deletes_an_item_removes_it(session, workspace_id, other_workspace_id, fake, synced):
    one = await _add(session, workspace_id, "One")
    await _add(session, other_workspace_id, "Two")
    await synced()
    assert len(fake.documents) == 2
    await items.delete_item(session, workspace_id, one.id)
    await session.execute(delete(Workspace).where(Workspace.id == other_workspace_id))
    await session.commit()
    await synced()
    assert fake.documents == {}
    assert (await session.scalars(select(SearchDocument.item_id))).all() == []


async def test_one_refused_document_does_not_hold_up_the_rest(session, workspace_id, fake, synced):
    fake.refuse = "Bad"
    for name in ("Good", "Bad", "Fine"):
        await _add(session, workspace_id, name)
    await synced()
    assert sorted(d["name"] for d in fake.documents.values()) == ["Fine", "Good"]


async def test_an_outage_loses_nothing(session, workspace_id, fake, synced, factory):
    fake.down = True
    await _add(session, workspace_id, "Kettle")
    with pytest.raises(relevan.RelevanError):
        await search_index.send_waiting(factory)
    fake.down = False
    await synced()
    assert len(fake.documents) == 1


async def test_a_mapping_that_changed_is_deployed(fake, factory):
    await search_index.sweep(factory)
    del fake.mapping[-1]["relevanMapping"]["fields"]["brand"]
    await search_index.sweep(factory)
    assert len(fake.mapping) == 2


# --- Searching over REST ---


@pytest.fixture
async def client(session):
    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
async def auth(session, workspace_id):
    _, token = await mcp_credentials.create_credential(session, workspace_id, "Till", MCPCredentialScope.read_write)
    return {"Authorization": f"Bearer {token}"}


async def test_relevans_order_wins_and_local_matches_follow(client, auth, session, workspace_id, fake, synced):
    a = await _add(session, workspace_id, "Drill bits")
    b = await _add(session, workspace_id, "Cordless drill")
    new = await _add(session, workspace_id, "Drill press")
    fake.order = [f"item-{b.id}", f"item-{a.id}"]
    found = (await client.get("/api/items", params={"search": "drill"}, headers=auth)).json()
    assert [i["id"] for i in found["items"]] == [b.id, a.id, new.id]
    assert found["total"] == 3 and found["search_id"] == "q1"
    by_name = await client.get("/api/items", params={"search": "drill", "sort": ItemSort.name.value}, headers=auth)
    assert [i["id"] for i in by_name.json()["items"]] == [b.id, a.id, new.id]


async def test_a_serial_number_comes_first_though_it_is_never_sent(client, auth, session, workspace_id, fake, synced):
    a = await _add(session, workspace_id, "Camera", serial_number="XK-99")
    b = await _add(session, workspace_id, "Lens")
    await synced()
    fake.order = [f"item-{b.id}"]
    found = (await client.get("/api/items", params={"search": "xk-99"}, headers=auth)).json()
    assert [i["id"] for i in found["items"]] == [a.id, b.id]


async def test_another_workspaces_items_never_show(client, auth, session, other_workspace_id, fake, synced):
    theirs = await _add(session, other_workspace_id, "Their drill")
    fake.order = [f"item-{theirs.id}", "item-99999"]
    found = (await client.get("/api/items", params={"search": "drill"}, headers=auth)).json()
    assert found["items"] == [] and found["total"] == 0


async def test_more_than_one_page_of_results(client, auth, session, workspace_id, fake, synced):
    made = [await _add(session, workspace_id, f"Box {n}") for n in range(130)]
    fake.order = [f"item-{i.id}" for i in made]
    params = {"search": "box", "skip": 110, "limit": 15}
    found = (await client.get("/api/items", params=params, headers=auth)).json()
    assert [i["id"] for i in found["items"]] == [i.id for i in made[110:125]]
    assert found["total"] == 130


async def test_local_search_answers_when_relevan_does_not(client, auth, session, workspace_id, fake, synced):
    await _add(session, workspace_id, "Kettle")
    fake.down = True
    for _ in range(2):
        found = (await client.get("/api/items", params={"search": "kettle"}, headers=auth)).json()
        assert found["total"] == 1 and found["search_id"] is None
    fake.down = False
    await client.get("/api/items", params={"search": "kettle"}, headers=auth)
    assert fake.searches == []  # still being left alone
    assert (await client.get("/api/search/autocomplete", params={"q": "ket"}, headers=auth)).json()["items"] == ["Kettle"]


async def test_a_failed_suggestion_does_not_stop_searches(session, workspace_id, fake, synced):
    fake.down = True
    assert await item_search.complete_names(workspace_id, "ket", 10) == []
    fake.down = False
    assert await item_search.rank(session, workspace_id, "kettle", "user:1") is not None


async def test_suggestions_are_in_relevans_order(client, auth, session, workspace_id, fake, synced):
    for name in ("Drill bits", "Drill press"):
        await _add(session, workspace_id, name)
    await synced()
    fake.order = list(reversed(fake.documents))
    found = (await client.get("/api/search/autocomplete", params={"q": "dri"}, headers=auth)).json()
    assert found["items"] == ["Drill press", "Drill bits"]
    assert fake.searches[-1]["mode"] == "autocomplete"


# --- Sessions, users and feedback ---


async def test_sessions_and_people(session, workspace_id, other_workspace_id, fake, synced):
    sam, kim = (item_search.searcher(workspace_id, user_id=n) for n in (1, 2))
    first = await item_search.rank(session, workspace_id, "tent", sam)
    await item_search.rank(session, workspace_id, "big tent", sam)
    await item_search.rank(session, workspace_id, "tent", kim)
    one, two, other = fake.searches
    assert "sessionId" not in one and two["sessionId"] == "s1" and "sessionId" not in other
    assert one["customerId"] == two["customerId"] != other["customerId"]
    assert "user" not in one["customerId"] and "1" != one["customerId"]

    await session.execute(update(SearchQuery).values(created_at=datetime.utcnow() - timedelta(minutes=31)))
    await item_search.rank(session, workspace_id, "tent", sam)
    assert "sessionId" not in fake.searches[-1]
    kept = await session.get(SearchQuery, first.query_id)
    assert "tent" not in str(vars(kept))


async def test_opening_and_using_a_result_is_reported(client, auth, session, workspace_id, fake, synced):
    await _add(session, workspace_id, "Tent pegs")
    tent = await _add(session, workspace_id, "Tent", area="Attic")
    await synced()
    found = (await client.get("/api/items", params={"search": "tent"}, headers=auth)).json()
    for item_id in (tent.id, 99999):
        click = {"search_id": found["search_id"], "item_id": item_id}
        assert (await client.post("/api/search/clicks", json=click, headers=auth)).status_code == 202
    await client.post(f"/api/items/{tent.id}/check-out", headers=auth)
    await client.post(f"/api/items/{tent.id}/check-in", headers=auth, json={})
    await client.put(f"/api/items/{tent.id}", headers=auth, json={"area": "Shed"})
    await client.put(f"/api/items/{tent.id}", headers=auth, json={"quantity": 2})
    await _reported()
    assert sorted((f["actionName"], f.get("label")) for f in fake.feedback if f["actionName"] == "conversion") == [
        ("conversion", "check_in"), ("conversion", "check_out"), ("conversion", "move"),
    ]  # fmt: skip
    [click] = [f for f in fake.feedback if f["actionName"] == "click"]
    assert click["objectId"] == f"item-{tent.id}" and click["position"] == 1
    assert {(f["sessionId"], f["customerId"]) for f in fake.feedback} == {("s1", fake.searches[0]["customerId"])}


async def test_only_who_searched_can_report_on_it(session, workspace_id, other_workspace_id, fake, synced):
    item = await _add(session, workspace_id, "Tent")
    await synced()
    sam = item_search.searcher(workspace_id, user_id=1)
    ranking = await item_search.rank(session, workspace_id, "tent", sam)
    await item_search.clicked(session, workspace_id, "user:2", ranking.query_id, item.id)
    await item_search.clicked(session, other_workspace_id, sam, ranking.query_id, item.id)
    await item_search.used(session, workspace_id, "user:2", item.id, "check_out")
    await session.execute(update(SearchQuery).values(created_at=datetime.utcnow() - timedelta(hours=2)))
    await item_search.used(session, workspace_id, sam, item.id, "check_out")
    await _reported()
    assert fake.feedback == []


async def test_old_searches_are_forgotten(session, workspace_id, fake, synced, factory):
    await item_search.rank(session, workspace_id, "tent", "user:1")
    await session.execute(update(SearchQuery).values(created_at=datetime.utcnow() - timedelta(days=8)))
    await session.commit()
    await search_index.sweep(factory)
    session.expire_all()
    assert (await session.scalars(select(SearchQuery))).all() == []


# --- Agents ---


async def test_an_agent_finds_and_uses_something(session, workspace_id, fake, synced, factory, monkeypatch):
    monkeypatch.setattr(mcp_server, "AsyncSessionLocal", factory)
    context = mcp_server._MCPAuthContext(workspace_id=workspace_id, scope=MCPCredentialScope.read_write)
    token = mcp_server._mcp_auth_ctx.set(context)

    async def call(tool, **arguments):
        [content] = await mcp_server.mcp.call_tool(tool, arguments)
        return json.loads(content.text)

    try:
        cord = await _add(session, workspace_id, "HDMI cord", area="Office")
        wrench = await _add(session, workspace_id, "Torque wrench")
        await synced()
        found = await call("find_item", query="hdmi cable")
        assert found["matches"][0]["id"] == cord.id and found["matches"][0]["confidence"] == "high"
        await call("get_item", item_id=cord.id)
        await call("check_out_item", item_id=cord.id)

        # Relevan's guesses are only ever suggestions.
        fake.order = [f"item-{wrench.id}"]
        found = await call("find_item", query="tightening bolts")
        assert found["matches"] == [] and found["suggestions"][0]["id"] == wrench.id
    finally:
        mcp_server._mcp_auth_ctx.reset(token)
    await _reported()
    assert {f["actionName"] for f in fake.feedback} == {"llm_judgment", "conversion"}


def test_merging_keeps_sure_matches_first():
    hits = [search.Hit(1, 2, "high", []), search.Hit(2, 1, "medium", []), search.Hit(3, 1, "medium", [])]
    merged = item_search.merge(search.SearchResult(hits, [], []), item_search.Ranking("q", [3, 1]))
    assert [h.id for h in merged.matches] == [1, 3, 2]


async def test_nothing_is_sent_when_it_is_off(session, workspace_id, fake, monkeypatch):
    monkeypatch.setattr(config, "RELEVAN_API_KEY", "")
    await _add(session, workspace_id, "Tent")
    assert await item_search.rank(session, workspace_id, "tent", "user:1") is None
    assert fake.searches == [] and (await session.scalars(select(Item.name))).all() == ["Tent"]
