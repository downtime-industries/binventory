"""QR labels: what's printed on them, where they lead, and who can follow."""

import re
import shutil
import subprocess

import pytest
from httpx import ASGITransport, AsyncClient

from app.auth.oauth import get_caller
from app.core import config
from app.database import get_session
from app.main import app
from app.models import LocationType, Membership, MembershipRole
from app.schemas import ItemCreate, LabelRequest
from app.services import items, labels, labels_pdf, locations, workspaces
from app.services.labels_pdf import SHEETS, Label, render
from app.services.pdf import FALLBACK_FONTS


@pytest.fixture
def printed(monkeypatch):
    """What was handed to the PDF: (labels, sheet, skip, outlines)."""
    calls = []

    def spy(*args):
        calls.append(args)
        return render(*args)

    monkeypatch.setattr(labels, "render", spy)
    return calls


@pytest.fixture
async def client(session):
    async def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_caller] = lambda: "alice"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


async def _bin(session, workspace_id, name="Bin 7"):
    area = await locations.create_location(session, workspace_id, "Garage", LocationType.area, None)
    shelf = await locations.create_location(session, workspace_id, "Shelf 2", LocationType.container, area.id)
    return area, shelf, await locations.create_location(session, workspace_id, name, LocationType.bin, shelf.id)


def _pages(pdf: bytes) -> int:
    return len(re.findall(rb"/Type /Page\b", pdf))


async def test_labels_say_where_and_link_to_the_place(session, workspace_id, printed, monkeypatch):
    monkeypatch.setattr(config, "FRONTEND_URL", "https://things.example/")
    area, shelf, bin = await _bin(session, workspace_id)
    pdf = await labels.create_labels(
        session, workspace_id, LabelRequest(location_ids=[bin.id, area.id, shelf.id, bin.id])
    )
    assert pdf.startswith(b"%PDF-")
    assert printed[0][0] == [
        Label("Bin 7", "Garage > Shelf 2", f"https://things.example/p/{bin.id}"),
        Label("Garage", "", f"https://things.example/p/{area.id}"),
        Label("Shelf 2", "Garage", f"https://things.example/p/{shelf.id}"),
    ]


async def test_other_workspaces_places_cannot_be_printed(session, workspace_id, other_workspace_id):
    _, _, mine = await _bin(session, workspace_id)
    _, _, theirs = await _bin(session, other_workspace_id, "Secret")
    with pytest.raises(locations.LocationError):
        await labels.create_labels(session, workspace_id, LabelRequest(location_ids=[mine.id, theirs.id]))


async def test_item_labels_say_where_it_is_kept(session, workspace_id, other_workspace_id, printed, monkeypatch):
    monkeypatch.setattr(config, "FRONTEND_URL", "https://things.example")
    saw = await items.create_item(session, workspace_id, ItemCreate(name="Saw", area="Shop", container="Wall", bin="Hook"))
    glue = await items.create_item(session, workspace_id, ItemCreate(name="glue"))
    await items.check_out_item(session, workspace_id, saw.id)
    area, *_ = await _bin(session, workspace_id)
    assert [(i.name, i.inside) for i in await labels.list_label_items(session, workspace_id)] == [
        ("glue", ""), ("Saw", "Shop > Wall > Hook")
    ]
    await labels.create_labels(
        session, workspace_id, LabelRequest(item_ids=[saw.id, glue.id], location_ids=[area.id])
    )
    assert printed[0][0] == [
        Label("Garage", "", f"https://things.example/p/{area.id}"),
        Label("Saw", "Shop > Wall > Hook", f"https://things.example/i/{saw.id}"),
        Label("glue", "", f"https://things.example/i/{glue.id}"),
    ]
    theirs = await items.create_item(session, other_workspace_id, ItemCreate(name="Secret"))
    with pytest.raises(locations.LocationError):
        await labels.create_labels(session, workspace_id, LabelRequest(item_ids=[theirs.id]))


async def test_item_labels_open_for_members_only(client, session, workspace_id, other_workspace_id):
    alice = await workspaces.get_or_create_user(session, "alice")
    session.add(Membership(user_id=alice.id, workspace_id=workspace_id, role=MembershipRole.borrower))
    await session.commit()
    mine = await items.create_item(session, workspace_id, ItemCreate(name="Saw"))
    theirs = await items.create_item(session, other_workspace_id, ItemCreate(name="Secret"))
    found = await client.get(f"/api/labels/items/{mine.id}")
    assert found.json() == {"id": mine.id, "workspace_id": workspace_id}
    assert (await client.get(f"/api/labels/items/{theirs.id}")).status_code == 404


def test_the_code_holds_the_link(monkeypatch):
    made = []
    real = labels_pdf.segno.make
    monkeypatch.setattr(labels_pdf.segno, "make", lambda content, **kw: made.append(content) or real(content, **kw))
    render([Label("a", "", "https://x.example/p/1")], SHEETS["avery-5160"])
    assert made == ["https://x.example/p/1"]


@pytest.mark.parametrize("sheet", SHEETS.values(), ids=SHEETS.keys())
def test_sheets_fit_the_page_and_fill_in_order(sheet):
    (x, y), (dx, dy), (w, h) = sheet.corner, sheet.step, sheet.size
    assert x + (sheet.columns - 1) * dx + w <= sheet.page[0]
    assert y + (sheet.rows - 1) * dy + h <= sheet.page[1]
    assert dx >= w and dy >= h - 0.01

    many = [Label(f"Bin {i}", "Garage", "https://x.example/p/1") for i in range(sheet.per_sheet)]
    assert _pages(render(many, sheet)) == 1
    assert _pages(render(many, sheet, skip=1)) == 2
    assert _pages(render(many[:1], sheet, skip=sheet.per_sheet - 1, outlines=True)) == 1


@pytest.mark.skipif(
    not shutil.which("pdftotext") or not FALLBACK_FONTS["droid"].exists(),
    reason="needs pdftotext and the fallback fonts",
)
@pytest.mark.parametrize("sheet", SHEETS.values(), ids=SHEETS.keys())
def test_awkward_names_stay_on_their_label(sheet):
    things = [
        Label("電気ケトル", "Kitchen", "https://x.example/p/1"),
        Label("W" * 400, "word " * 200, "https://x.example/p/2"),
        Label("\x00\n", "", "https://" + "long." * 20 + "example/p/3"),
        Label("Last", "Garage > Shelf", "https://x.example/p/4"),
    ]
    pdf = render(things, sheet)
    assert _pages(pdf) == 1
    boxes = subprocess.run(["pdftotext", "-bbox", "-", "-"], input=pdf, capture_output=True, check=True).stdout.decode()
    words = re.findall(r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)<', boxes)
    text = "".join(word[4] for word in words)
    assert "電気ケトル" in text and "Kitchen" in text and "Unnamed" in text and "Last" in text and "…" in text
    # Every word sits inside some label, bar the space above and below letters.
    for *box, _ in words:
        left, top, right, bottom = (float(n) * 25.4 / 72 for n in box)
        assert any(
            x - 0.1 <= left and right <= x + sheet.size[0] + 0.1 and y - 1 <= top and bottom <= y + sheet.size[1] + 1
            for x, y in (
                (sheet.corner[0] + i % sheet.columns * sheet.step[0], sheet.corner[1] + i // sheet.columns * sheet.step[1])
                for i in range(len(things))
            )
        ), box


async def test_routes(client, session, workspace_id, other_workspace_id, monkeypatch):
    # Someone in two workspaces, with either one open.
    alice = await workspaces.get_or_create_user(session, "alice")
    session.add(Membership(user_id=alice.id, workspace_id=workspace_id, role=MembershipRole.owner))
    session.add(Membership(user_id=alice.id, workspace_id=other_workspace_id, role=MembershipRole.member))
    await session.commit()
    _, _, bin = await _bin(session, other_workspace_id)
    here = {"X-Workspace-Id": str(workspace_id)}

    found = await client.get(f"/api/labels/{bin.id}", headers=here)
    assert found.json() == {"id": bin.id, "type": "bin", "workspace_id": other_workspace_id}
    for missing in (bin.id + 1, 2**31 - 1):
        assert (await client.get(f"/api/labels/{missing}")).status_code == 404
    assert (await client.get(f"/api/labels/{2**70}")).status_code == 422

    assert (await client.post("/api/labels", json={"location_ids": [bin.id]}, headers=here)).status_code == 422
    there = {"X-Workspace-Id": str(other_workspace_id)}
    made = await client.post("/api/labels", json={"location_ids": [bin.id]}, headers=there)
    assert made.status_code == 200 and made.headers["content-type"] == "application/pdf"
    for bad in ({"location_ids": []}, {"location_ids": [bin.id], "sheet": "x"}, {"location_ids": [bin.id], "skip": -1}):
        assert (await client.post("/api/labels", json=bad, headers=there)).status_code == 422

    monkeypatch.setattr(config, "FRONTEND_URL", "http://localhost:8000")
    assert (await client.get("/api/labels", headers=here)).json()["opens_on_phones"] is False
    monkeypatch.setattr(config, "FRONTEND_URL", "https://things.example")
    settings = (await client.get("/api/labels", headers=here)).json()
    assert settings["opens_on_phones"] is True and settings["address"] == "https://things.example"
    assert {sheet["id"] for sheet in settings["sheets"]} == set(SHEETS)


async def test_strangers_cannot_follow_a_label(client, session, workspace_id, other_workspace_id):
    alice = await workspaces.get_or_create_user(session, "alice")
    session.add(Membership(user_id=alice.id, workspace_id=workspace_id, role=MembershipRole.owner))
    await session.commit()
    _, _, theirs = await _bin(session, other_workspace_id)
    assert (await client.get(f"/api/labels/{theirs.id}")).status_code == 404
