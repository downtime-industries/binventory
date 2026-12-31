"""What an agent's search finds, and just as much, what it doesn't."""

import time

import pytest

from app.models import LocationType
from app.schemas import ItemCreate
from app.services import items as items_service
from app.services import search
from app.services.places import Place

GARAGE = Place("Garage", LocationType.area)
SHELF = Place("Shelf", LocationType.container, GARAGE)
BIN = Place("Bin 3", LocationType.bin, SHELF)
KITCHEN = Place("Kitchen", LocationType.area)
ATTIC = Place("Attic", LocationType.area)
PLACES = [GARAGE, SHELF, BIN, KITCHEN, ATTIC]

STOCK = [
    ("HDMI cord, 6ft", None, BIN, ["cables"]),
    ("USB-C cable", "Braided, for charging the phone", BIN, ["cables"]),
    ("Phillips screwdriver", None, SHELF, ["tools"]),
    ("Screwdriver set", "Torx and flathead", SHELF, ["tools"]),
    ("Hammer", None, SHELF, ["tools"]),
    ("Hammer drill", "Bosch", SHELF, ["tools"]),
    ("Drill bits", None, SHELF, ["tools"]),
    ("AA batteries", None, KITCHEN, []),
    ("Torch", "Waterproof", ATTIC, ["camping"]),
    ("Tent", "Four person", ATTIC, ["camping"]),
    ("Christmas lights", None, ATTIC, ["holiday"]),
    ("Raspberry Pi 5", None, BIN, ["electronics"]),
    ("Tool box", None, GARAGE, []),
    ("Samsung TV", None, None, []),
    ("Ladder", None, GARAGE, []),
    ("Bread knives", None, KITCHEN, []),
    ("Band-Aids", None, KITCHEN, []),
    ("Winter jacket", "Navy, size L", ATTIC, []),
    ("Crème brûlée torch", None, KITCHEN, []),
    ("Cable ties", None, BIN, []),
    ("Tablet", None, None, []),
    ("WD-40", None, SHELF, []),
    ("Отвёртка", None, SHELF, []),
]
RECORDS = [
    search.Record(i, name, description, place, tags)
    for i, (name, description, place, tags) in enumerate(STOCK)
]


def _names(hits):
    return [STOCK[h.id][0] for h in hits]


@pytest.mark.parametrize(
    "query, expected",
    [
        ("hdmi cable", "HDMI cord, 6ft"),
        ("where is my hdmi cable?", "HDMI cord, 6ft"),
        ("cable hdmi", "HDMI cord, 6ft"),
        ("6 foot hdmi lead", "HDMI cord, 6ft"),
        ("HDMI cords", "HDMI cord, 6ft"),
        ("hammer", "Hammer"),
        ("hammers", "Hammer"),
        ("hammer drill", "Hammer drill"),
        ("drill", "Hammer drill"),  # not "Drill bits"
        ("bosch drill", "Hammer drill"),
        ("screwdrvier", "Phillips screwdriver"),  # both screwdrivers tie, so the older one
        ("philips screwdriver", "Phillips screwdriver"),
        ("screw driver set", "Screwdriver set"),
        ("battery", "AA batteries"),
        ("batery", "AA batteries"),
        ("have we got any AA batteries", "AA batteries"),
        ("flashlight", "Torch"),
        ("rasp", "Raspberry Pi 5"),
        ("toolbox", "Tool box"),
        ("television", "Samsung TV"),
        ("lader", "Ladder"),
        ("bread knife", "Bread knives"),
        ("band aid", "Band-Aids"),
        ("bandages", "Band-Aids"),
        ("navy coat", "Winter jacket"),
        ("creme brulee torch", "Crème brûlée torch"),
        ("wd40", "WD-40"),
        ("отвертка", "Отвёртка"),
        ("the drill in the garage", "Hammer drill"),
        ("which bin is the usb cable in", "USB-C cable"),
        ("xmas lights", "Christmas lights"),
        ("four person tent", "Tent"),
    ],
)
def test_finds(query, expected):
    result = search.rank(query, RECORDS, PLACES)
    assert _names(result.matches)[:1] == [expected]


@pytest.mark.parametrize("query", ["camping", "attic", "garage shelf", "bin 3"])
def test_finds_by_tag_or_place(query):
    found = _names(search.rank(query, RECORDS, PLACES).matches)
    expected = {"camping": "Tent", "attic": "Tent", "garage shelf": "Hammer", "bin 3": "Raspberry Pi 5"}
    assert expected[query] in found


@pytest.mark.parametrize(
    "query",
    [
        "violin",
        "unicorn",
        "passport",
        "table",  # not "Tablet"
        "hamper",  # not "Hammer"
        "vga cable",
        "kitchen scale",
        "battery charger",
        "tent pegs",
        "rake",
        "lawn mower",
        "car",
        "4",
        "???",
    ],
)
def test_does_not_claim_to_find_what_is_not_there(query):
    result = search.rank(query, RECORDS, PLACES)
    assert _names(result.matches) == []
    assert all(h.confidence == "low" for h in result.suggestions)


def test_unrelated_queries_get_no_suggestions_either():
    for query in ("violin", "unicorn", "passport", "lawn mower"):
        assert search.rank(query, RECORDS, PLACES).suggestions == []


def test_confidence_is_high_only_when_the_words_are_really_there():
    def top(query):
        return search.rank(query, RECORDS, PLACES).matches[0].confidence

    assert top("hdmi cable") == "high"
    assert top("cable tie") == "high"
    assert top("rasp") == "medium"
    assert top("screwdrvier") == "medium"


def test_name_key_ignores_case_order_plurals_and_punctuation():
    assert search.name_key("HDMI cords, 6ft") == search.name_key("6 ft hdmi cord")
    assert search.name_key("Hammer") != search.name_key("Hammer drill")


async def test_never_reads_another_workspace(session, workspace_id, other_workspace_id):
    await items_service.create_item(
        session, other_workspace_id, ItemCreate(name="Secret lamp", area="Vault", tags=["hidden"])
    )
    await items_service.create_item(session, workspace_id, ItemCreate(name="Mug", area="Kitchen"))
    for query in ("secret lamp", "vault", "hidden"):
        assert await search.search_items(session, workspace_id, query) == search.SearchResult([], [], [])
    assert len((await search.search_items(session, other_workspace_id, "vault")).matches) == 1


def test_five_thousand_items_stay_fast():
    records = [
        search.Record(i, f"{STOCK[i % len(STOCK)][0]} {i}", f"Bought in {1990 + i % 35} box{i:x} label", BIN, ["tools"])
        for i in range(5000)
    ]
    started = time.perf_counter()
    search.rank("where is my hdmi cable", records, PLACES)
    # Far above the real time, so a busy machine doesn't fail it.
    assert time.perf_counter() - started < 3
