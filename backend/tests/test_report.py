"""The insurance report: what goes in it, who gets photos, and that the PDF
holds up with awkward data."""

import io
import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image

from app.auth.oauth import get_current_user
from app.core import config
from app.database import get_session
from app.main import app
from app.schemas import ItemCreate, ReportRequest
from app.services import attachments, entitlements, items, locations, report, report_pdf
from app.services.pdf import FALLBACK_FONTS
from app.services.report_pdf import Report, ReportItem
from tests.image_helpers import make_jpeg


@pytest.fixture
def rendered(monkeypatch):
    """What was handed to the PDF: (report, photos)."""
    calls = []

    def spy(what, photos):
        calls.append((what, photos))
        return report_pdf.render(what, photos)

    monkeypatch.setattr(report, "render", spy)
    return calls


@pytest.fixture
async def client(session, storage_backend):
    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_current_user] = lambda: "alice"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _add(session, workspace_id, name, **fields):
    return await items.create_item(session, workspace_id, ItemCreate(name=name, **fields))


async def _photo(session, workspace_id, item_id):
    return await attachments.create_attachment(session, workspace_id, make_jpeg(), "image/jpeg", "a.jpg", item_id=item_id)


async def _make(session, workspace_id, **options):
    pdf = await report.create_report(session, workspace_id, ReportRequest(**options))
    assert pdf.startswith(b"%PDF-")
    return pdf


async def test_holds_everything_about_an_item(session, workspace_id, storage_backend, rendered):
    drill = await _add(
        session, workspace_id, "Drill", area="Garage", container="Shelf A", bin="Bin 2", quantity=2, cost=99.5,
        brand="DeWalt", model="DCD777", serial_number="SN-1", purchase_date="2026-01-05", warranty_until="2029-01-05",
    )
    await _photo(session, workspace_id, drill.id)
    await _add(session, workspace_id, "Loose thing")
    await _make(session, workspace_id)

    made, photos = rendered[0]
    by_name = {item.name: item for item in made.items}
    item = by_name["Drill"]
    assert (item.section, item.place, item.total) == ("Garage", "Garage > Shelf A > Bin 2", 199.0)
    assert (item.brand, item.model, item.serial_number) == ("DeWalt", "DCD777", "SN-1")
    assert (item.purchase_date, item.warranty_until) == (date(2026, 1, 5), date(2029, 1, 5))
    assert len(item.photo_keys) == 1 and set(photos) == set(item.photo_keys)
    assert by_name["Loose thing"].section == report_pdf.NO_PLACE
    assert made.photos_left_out == 0


async def test_only_one_place_and_only_what_costs_enough(session, workspace_id, rendered):
    drill = await _add(session, workspace_id, "Drill", area="Garage", container="Shelf A", cost=100)
    await _add(session, workspace_id, "Tape", area="Garage", cost=3)
    await _add(session, workspace_id, "Sofa", area="Lounge", cost=900)
    # In use, but it still belongs to the garage.
    await items.check_out_item(session, workspace_id, drill.id)
    garage = next(l for l in await locations.list_locations(session, workspace_id) if l.name == "Garage")

    await _make(session, workspace_id, location_id=garage.id)
    await _make(session, workspace_id, location_id=garage.id, min_cost=50)
    first, second = (call[0] for call in rendered)
    assert {i.name for i in first.items} == {"Drill", "Tape"}
    assert [(i.name, i.place) for i in second.items] == [("Drill", "Garage > Shelf A (checked out)")]
    assert (second.scope, second.min_cost) == ("Garage", 50)

    with pytest.raises(report.ReportError, match="No items match"):
        await _make(session, workspace_id, min_cost=5000)
    with pytest.raises(report.ReportError, match="doesn't exist"):
        await _make(session, workspace_id, location_id=999999)


async def test_other_workspaces_stay_out(session, workspace_id, other_workspace_id, storage_backend, rendered):
    theirs = await _add(session, other_workspace_id, "Their ring", area="Safe", cost=5000)
    await _photo(session, other_workspace_id, theirs.id)
    await _add(session, workspace_id, "Mine", area="Desk", cost=1)
    safe = next(l for l in await locations.list_locations(session, other_workspace_id) if l.name == "Safe")

    await _make(session, workspace_id)
    made, photos = rendered[0]
    assert [i.name for i in made.items] == ["Mine"] and photos == {}
    with pytest.raises(report.ReportError):
        await _make(session, workspace_id, location_id=safe.id)
    summary = await report.get_summary(session, workspace_id)
    assert (summary.item_count, summary.total_cost) == (1, 1)


async def test_summary_counts_what_is_missing(session, workspace_id, storage_backend):
    full = await _add(session, workspace_id, "Full", cost=10, quantity=3, serial_number="1")
    await _photo(session, workspace_id, full.id)
    await _photo(session, workspace_id, full.id)
    await _add(session, workspace_id, "Bare")
    summary = await report.get_summary(session, workspace_id)
    assert summary.model_dump() == {
        "item_count": 2, "total_cost": 30, "without_cost": 1, "without_photo": 1, "without_serial_number": 1,
        "photos_included": True,
    }


async def test_free_plan_leaves_photos_out(session, workspace_id, storage_backend, rendered, monkeypatch):
    monkeypatch.setattr(config, "FREE_REPORT_PHOTOS", False)
    item = await _add(session, workspace_id, "Drill", cost=5)
    await _photo(session, workspace_id, item.id)

    assert not (await report.get_summary(session, workspace_id)).photos_included
    await _make(session, workspace_id)
    assert rendered[-1][1] == {}

    await entitlements.set_entitlements(
        session, workspace_id, plan_name="solo", max_members=1, mcp_enabled=True, storage_quota_bytes=None
    )
    assert (await report.get_summary(session, workspace_id)).photos_included
    await _make(session, workspace_id)
    assert len(rendered[-1][1]) == 1


async def test_photo_limits_favour_expensive_items(session, workspace_id, storage_backend, rendered, monkeypatch):
    monkeypatch.setattr(report, "MAX_PHOTOS", 3)
    monkeypatch.setattr(report, "PHOTOS_PER_ITEM", 2)
    cheap = await _add(session, workspace_id, "Cheap", cost=1)
    dear = await _add(session, workspace_id, "Dear", cost=1000)
    for item in (cheap, dear):
        for _ in range(3):
            await _photo(session, workspace_id, item.id)
    await _make(session, workspace_id)
    made, photos = rendered[0]
    assert {i.name: len(i.photo_keys) for i in made.items} == {"Cheap": 1, "Dear": 2}
    assert len(photos) == 3 and made.photos_left_out == 3


async def test_a_missing_photo_does_not_stop_the_report(session, workspace_id, storage_backend, rendered):
    item = await _add(session, workspace_id, "Drill", cost=5)
    photo = await _photo(session, workspace_id, item.id)
    await storage_backend.delete(photo.thumbnail_storage_key)
    await _make(session, workspace_id)
    assert rendered[0][0].photos_left_out == 1


def test_date_is_the_callers_but_only_if_it_is_today_somewhere():
    now = datetime.now(timezone.utc).date()
    assert report._report_date(now - timedelta(days=1)) == now - timedelta(days=1)
    assert report._report_date(now - timedelta(days=2)) == now
    assert report._report_date(None) == now



def test_awkward_items_still_print():
    see_through = io.BytesIO()
    Image.new("RGBA", (40, 400), (255, 0, 0, 0)).save(see_through, "PNG")
    long = "W" * 400 + " " + "word " * 900
    things = [
        ReportItem(name=long, section="A" * 300, place=long[:900], description=long, brand="B" * 200, model="M" * 200,
                   serial_number="S" * 300, cost=1e9, quantity=1_000_000, photo_keys=["png", "bad", "gone"]),
        ReportItem(name="Ünïcödé 日本語 Привет 🎸 {nb} **x**\n\x00tab\t", section="a", place="a", quantity=0),
        ReportItem(name="\u200b", section=report_pdf.NO_PLACE),
    ]
    pdf = report_pdf.render(
        Report(items=things, day=date(2026, 12, 31), prepared_for=long[:200], address="\n", scope="日本"),
        {"png": see_through.getvalue(), "bad": b"not an image"},
    )
    assert pdf.startswith(b"%PDF-")


@pytest.mark.skipif(
    not shutil.which("pdftotext") or not FALLBACK_FONTS["droid"].exists(),
    reason="needs pdftotext and the fallback fonts",
)
def test_text_after_other_alphabets_is_readable():
    # Each of these ends a line in a fallback font, with our own font next.
    things = [
        ReportItem(name="電気ケトル", section="a", place="a", cost=40),
        ReportItem(name="Чайник 茶", section="a", place="象", cost=51, brand="象印", model="M-1"),
        ReportItem(name="Pot", section="a", place="a", cost=62, description="電" * 90 + " plain ending"),
    ]
    pdf = report_pdf.render(Report(items=things, day=date(2026, 12, 31), address="東京", policy_number="P-9"), {})
    text = subprocess.run(["pdftotext", "-layout", "-", "-"], input=pdf, capture_output=True, check=True).stdout.decode()
    for expected in ("電気ケトル", "$40.00", "$51.00", "$62.00", "象印", "M-1", "plain ending", "P-9"):
        assert expected in text


def test_same_name_places_group_once():
    things = [ReportItem(name=str(i), section=s, place=s) for i, s in enumerate(["Garage", "garage", "Garage", "garage"])]
    things.append(ReportItem(name="out", section=report_pdf.NO_PLACE, place="(checked out)"))
    things.append(ReportItem(name="loose", section=report_pdf.NO_PLACE))
    seen = []
    original = report_pdf._summary_page
    try:
        report_pdf._summary_page = lambda pdf, what, sections: (seen.extend(sections), original(pdf, what, sections))
        report_pdf.render(Report(items=things, day=date(2026, 1, 1)), {})
    finally:
        report_pdf._summary_page = original
    assert [(name, len(members)) for name, members in seen] == [("Garage", 2), ("garage", 2), (report_pdf.NO_PLACE, 2)]


async def test_routes(client, workspace_id):
    empty = await client.post("/api/report", json={})
    assert empty.status_code == 422 and "nothing to put" in empty.json()["detail"]

    await client.post("/api/items", json={"name": "Drill", "cost": 5})
    assert (await client.get("/api/report")).json()["item_count"] == 1
    made = await client.post("/api/report", json={"prepared_for": "Sam", "today": "2026-12-31"})
    assert made.status_code == 200 and made.content.startswith(b"%PDF-")
    assert made.headers["content-type"] == "application/pdf"
    assert made.headers["cache-control"] == "no-store"
    assert (await client.post("/api/report", json={"min_cost": -1})).status_code == 422
