"""Filling in an item from a product link, with the page and model faked."""

import asyncio
import base64
import json

import httpx
import pytest

from app.auth.oauth import get_current_user
from app.core import config
from app.database import get_session
from app.main import app
from app.models import AutofillUsage
from app.services import autofill, entitlements, tags
from app.services.autofill import AutofillError, AutofillUnavailable
from app.services.entitlements import EntitlementLimitError
from tests.image_helpers import make_jpeg

URL = "https://shop.example/drill"
PRODUCT = {
    "@type": "Product",
    "name": "DEWALT 20V MAX* Cordless Drill &amp; Driver",
    "brand": {"@type": "Brand", "name": "DEWALT"},
    "mpn": "DCD777B",
    "image": ["//img.example/a b.jpg"],
    "description": "<p>A drill.</p>",
    "offers": {"@type": "Offer", "price": "83.98", "priceCurrency": "USD"},
}
AI = {
    "is_one_product": True, "name": "DEWALT 20V cordless drill", "brand": "Wrong", "model": None,
    "price_usd": 14.99, "description": "Brushless drill, tool only.", "tags": ["Tools", "drills", "tools"],
}  # fmt: skip


@pytest.fixture
def web(monkeypatch):
    """What each outside service answers. Records what it was sent."""

    class Web:
        page = {"markdown": "# Drill\n\n$83.98", "metadata": {"statusCode": 200, "jsonLd": [PRODUCT]}}
        page_status = 200
        page_body = None
        ai = AI
        ai_status = 200
        sent = []
        photos = []
        photo_size = (400, 300)

    state = Web()
    state.sent, state.photos = [], []

    def handle(request):
        body = json.loads(request.content)
        state.sent.append((str(request.url), request.headers.get("authorization"), body))
        if request.url.host == "api.firecrawl.dev":
            return httpx.Response(state.page_status, json=state.page_body or {"success": True, "data": state.page})
        content = state.ai if isinstance(state.ai, str) else json.dumps(state.ai)
        return httpx.Response(state.ai_status, json={"choices": [{"message": {"content": content}}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        autofill.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw)
    )

    async def fetch_public(url, accept, max_bytes):
        state.photos.append(url)
        return make_jpeg(*state.photo_size)

    monkeypatch.setattr(autofill, "fetch_public", fetch_public)
    monkeypatch.setattr(config, "FIRECRAWL_API_KEY", "fc-test")
    monkeypatch.setattr(config, "AUTOFILL_AI_URL", "https://ai.example/api")
    monkeypatch.setattr(config, "AUTOFILL_AI_KEY", "ai-test")
    monkeypatch.setattr(config, "AUTOFILL_AI_MODEL", "qwen")
    return state


async def _used(session, workspace_id):
    usage = await session.get(AutofillUsage, (workspace_id, autofill._month()), populate_existing=True)
    return (usage.used, usage.attempts) if usage else None


async def test_labels_give_the_facts_and_the_model_the_words(session, workspace_id, web):
    await tags.get_or_create_tag(session, workspace_id, "Tools")
    await session.commit()
    result = await autofill.autofill(session, workspace_id, URL + "#reviews")
    assert result.model_dump(exclude={"photo"}) == {
        "url": URL, "name": "DEWALT 20V cordless drill", "brand": "DEWALT", "model": "DCD777B", "cost": 83.98,
        "description": "Brushless drill, tool only.", "tags": ["Tools", "drills"],
    }  # fmt: skip
    assert web.photos == ["https://img.example/a%20b.jpg"]
    assert result.photo.content_type == "image/jpeg" and base64.b64decode(result.photo.data)[:2] == b"\xff\xd8"
    (page_url, page_auth, page_body), (ai_url, ai_auth, ai_body) = web.sent
    assert (page_url, page_auth, page_body["url"]) == ("https://api.firecrawl.dev/v2/scrape", "Bearer fc-test", URL)
    assert (ai_url, ai_auth, ai_body["model"]) == ("https://ai.example/api/chat/completions", "Bearer ai-test", "qwen")
    assert await _used(session, workspace_id) == (1, 1)


@pytest.mark.parametrize("problem", ["off", "error", "nonsense", "not json"])
async def test_works_without_the_model(session, workspace_id, web, monkeypatch, problem):
    if problem == "off":
        monkeypatch.setattr(config, "AUTOFILL_AI_URL", "")
    web.ai_status = 500 if problem == "error" else 200
    web.ai = {"nonsense": "[1, 2]", "not json": "Sure! Here it is"}.get(problem, AI)
    result = await autofill.autofill(session, workspace_id, URL)
    assert result.name == "DEWALT 20V MAX* Cordless Drill & Driver"
    assert (result.cost, result.description, result.tags) == (83.98, "A drill.", [])


@pytest.mark.parametrize("wrap", ["<think>is {it}?</think>\n%s", "```json\n%s\n```"])
async def test_reads_loose_model_replies(session, workspace_id, web, wrap):
    web.ai = wrap % json.dumps(AI)
    assert (await autofill.autofill(session, workspace_id, URL)).name == AI["name"]


async def test_page_without_labels(session, workspace_id, web):
    web.page = {
        "markdown": "![Other](https://i.example/ad.jpg)\n[Buy me](https://x.example)\n"
        "![DEWALT 20V Cordless Drill](https://i.example/drill.jpg)\n"
        "# DEWALT 20V\\* Cordless Drill\n[Visit](https://shop.example/brand) $83.98",
        "metadata": {"statusCode": 200},
    }
    web.ai = {**AI, "brand": "DEWALT", "price_usd": 83.98}
    result = await autofill.autofill(session, workspace_id, URL)
    assert (result.brand, result.cost) == ("DEWALT", 83.98)
    assert web.photos == ["https://i.example/drill.jpg"]
    shown = json.loads(web.sent[1][2]["messages"][1]["content"])["text"]
    assert shown == "# DEWALT 20V\\* Cordless Drill\nVisit $83.98"


@pytest.mark.parametrize(
    "offers, price",
    [
        ({"price": 10, "priceCurrency": "EUR"}, None),
        ([{"price": 10, "priceCurrency": "EUR"}, {"price": "1,299.00", "priceCurrency": "USD"}], 1299.0),
        ({"lowPrice": 5, "highPrice": 9, "priceCurrency": "USD"}, None),
        ({"lowPrice": 9, "highPrice": 9, "priceCurrency": "USD"}, 9.0),
        ({"@type": "AggregateOffer", "offers": [{"price": 7}]}, 7.0),
        ({"priceSpecification": [{"price": 8, "priceCurrency": "USD"}]}, 8.0),
        ({"price": "free"}, None), ({"price": -1}, None), ({"price": "nan"}, None), ({"price": True}, None),
        (None, None), ("x", None),
    ],
)  # fmt: skip
def test_prices(offers, price):
    assert autofill._offer_price(offers) == price


@pytest.mark.parametrize(
    "json_ld", [[{"@graph": [{"@type": "WebPage"}, PRODUCT]}], [[PRODUCT]], [{"@type": ["Thing", "Product"], "name": "X"}]]
)
def test_finds_nested_labels(json_ld):
    assert autofill._labelled_product({"jsonLd": json_ld})["name"]


@pytest.mark.parametrize("json_ld", [None, "x", [None, 1], [{"@type": 5}], [{"@type": "WebSite", "name": "Shop"}]])
def test_odd_labels_are_ignored(json_ld):
    assert autofill._labelled_product({"jsonLd": json_ld}) == {}


def test_odd_hyphens_and_spaces_are_plain():
    assert autofill._text("Over\u2011ear,\u202f3\u00a0ft\n <b>x</b>", 50) == "Over-ear, 3 ft x"


async def test_small_photos_and_logos_are_passed_over(session, workspace_id, web):
    product = {**PRODUCT, "image": "https://shop.example/LOGO.png"}
    web.page = {
        "markdown": "![DEWALT 20V MAX Cordless Drill Driver](https://m.media-amazon.com/images/I/6_x._AC_SS115_.jpg)",
        "metadata": {"statusCode": 200, "jsonLd": [product], "ogImage": "/og.jpg"},
    }
    web.photo_size = (299, 200)
    assert (await autofill.autofill(session, workspace_id, URL)).photo is None
    assert web.photos == ["https://shop.example/og.jpg", "https://m.media-amazon.com/images/I/6_x.jpg"]


async def test_a_missing_photo_is_fine(session, workspace_id, web, monkeypatch):
    async def refuse(*args):
        raise ValueError("no")

    monkeypatch.setattr(autofill, "fetch_public", refuse)
    assert (await autofill.autofill(session, workspace_id, URL)).photo is None


@pytest.mark.parametrize(
    "url",
    [
        "", "drill", "javascript:alert(1)", "file:///etc/passwd", "ftp://shop.example/x", "http://localhost/x",
        "http://127.0.0.1/", "http://192.168.1.1/admin", "http://[::1]/", "https://user:pw@shop.example/", "http://2130706433/",
        "https://shop.example:x/", "two words.example",
    ],
)  # fmt: skip
async def test_other_links_are_refused_for_free(session, workspace_id, web, url):
    with pytest.raises(AutofillError):
        await autofill.autofill(session, workspace_id, url)
    assert web.sent == [] and await _used(session, workspace_id) is None


def test_a_link_can_leave_out_https():
    assert autofill.check_link(" www.shop.example/a?b=1#c ") == "https://www.shop.example/a?b=1"


async def test_unreadable_pages_are_free(session, workspace_id, web):
    web.page = {"markdown": "Not found", "metadata": {"statusCode": 404}}
    with pytest.raises(AutofillError, match="isn't there"):
        await autofill.autofill(session, workspace_id, URL)
    web.page = {"markdown": "# Tents", "metadata": {"statusCode": 200}}
    web.ai = {**AI, "is_one_product": False}
    with pytest.raises(AutofillError, match="one product"):
        await autofill.autofill(session, workspace_id, URL)
    web.page_status, web.page_body = 408, {"success": False, "code": "SCRAPE_TIMEOUT"}
    with pytest.raises(AutofillError, match="couldn't be read"):
        await autofill.autofill(session, workspace_id, URL)
    web.page_status = 402
    with pytest.raises(AutofillUnavailable):
        await autofill.autofill(session, workspace_id, URL)
    assert await _used(session, workspace_id) == (0, 4)


async def test_the_monthly_limit(session, workspace_id, other_workspace_id, web, monkeypatch):
    monkeypatch.setattr(config, "FREE_AUTOFILL_MONTHLY_LIMIT", 2)
    for _ in range(2):
        await autofill.autofill(session, workspace_id, URL)
    with pytest.raises(EntitlementLimitError, match="its 2 autofills"):
        await autofill.autofill(session, workspace_id, URL)
    status = await autofill.get_status(session, workspace_id)
    assert (status.enabled, status.used, status.limit) == (True, 2, 2)

    # Another workspace, a paid plan and a new month each have their own.
    await autofill.autofill(session, other_workspace_id, URL)
    await entitlements.set_entitlements(session, workspace_id, "solo", 1, True, 1, autofill_monthly_limit=3)
    await autofill.autofill(session, workspace_id, URL)
    with pytest.raises(EntitlementLimitError):
        await autofill.autofill(session, workspace_id, URL)
    monkeypatch.setattr(autofill, "_month", lambda: "2099-01")
    await autofill.autofill(session, workspace_id, URL)


async def test_failures_are_not_endless(session, workspace_id, web, monkeypatch):
    monkeypatch.setattr(config, "FREE_AUTOFILL_MONTHLY_LIMIT", 1)
    web.page = {"metadata": {"statusCode": 404}}
    for _ in range(3):
        with pytest.raises(AutofillError):
            await autofill.autofill(session, workspace_id, URL)
    with pytest.raises(EntitlementLimitError):
        await autofill.autofill(session, workspace_id, URL)
    assert len(web.sent) == 3


async def test_links_sent_together_stay_under_the_limit(engine, session, workspace_id, web, monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    monkeypatch.setattr(config, "FREE_AUTOFILL_MONTHLY_LIMIT", 2)

    async def one():
        async with async_sessionmaker(engine, expire_on_commit=False)() as own:
            return await autofill.autofill(own, workspace_id, URL)

    results = await asyncio.gather(*(one() for _ in range(5)), return_exceptions=True)
    assert sum(isinstance(r, EntitlementLimitError) for r in results) == 3
    assert await _used(session, workspace_id) == (2, 2)


async def test_self_hosted_has_no_limit(session, workspace_id, web):
    assert (await autofill.get_status(session, workspace_id)).limit is None


@pytest.fixture
async def client(session, workspace_id, storage_backend):
    async def override():
        yield session

    app.dependency_overrides[get_session] = override
    app.dependency_overrides[get_current_user] = lambda: "alice"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def test_routes(client, session, workspace_id, monkeypatch):
    monkeypatch.setattr(config, "FIRECRAWL_API_KEY", "")
    assert (await client.get("/api/autofill")).json() == {"enabled": False, "used": 0, "limit": None}
    assert (await client.post("/api/autofill", json={"url": URL})).status_code == 503

    monkeypatch.setattr(config, "FIRECRAWL_API_KEY", "x")
    assert (await client.post("/api/autofill", json={"url": "nope"})).status_code == 422
    monkeypatch.setattr(config, "FREE_AUTOFILL_MONTHLY_LIMIT", 0)
    refused = await client.post("/api/autofill", json={"url": URL})
    assert refused.status_code == 402 and "its 0 autofills" in refused.json()["detail"]

    app.dependency_overrides.pop(get_current_user)
    assert (await client.post("/api/autofill", json={"url": URL})).status_code == 401


DETAILS = {
    "brand": "Sony", "model": "WH-1000XM5", "serial_number": "S01-77", "purchase_date": "2026-05-31",
    "warranty_until": "2028-02-29",
}  # fmt: skip


async def test_item_details_round_trip(client):
    item = (await client.post("/api/items", json={"name": "Headphones", **DETAILS})).json()
    assert {k: item[k] for k in DETAILS} == DETAILS
    for word in ("sony", "1000XM5", "s01-77"):
        assert (await client.get("/api/items", params={"search": word})).json()["total"] == 1, word

    url = f"/api/items/{item['id']}"
    assert (await client.put(url, json={"name": "Cans"})).json()["model"] == "WH-1000XM5"
    cleared = (await client.put(url, json={"brand": "", "purchase_date": "", "warranty_until": "2029-01-01"})).json()
    assert (cleared["brand"], cleared["purchase_date"], cleared["warranty_until"]) == (None, None, "2029-01-01")

    # The form sends blanks for what was left empty.
    blank = await client.post("/api/items", json={"name": "Hammer", **dict.fromkeys(DETAILS, "")})
    assert blank.status_code == 200 and blank.json()["purchase_date"] is None
    for bad in ({"purchase_date": "31/05/2026"}, {"brand": "x" * 201}):
        assert (await client.post("/api/items", json={"name": "x", **bad})).status_code == 422
