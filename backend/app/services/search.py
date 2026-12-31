"""Forgiving item search for agents: "where is my hdmi cable?" finds
"HDMI cord, 6ft".

Scores every item in one workspace in memory, which is fast enough for a few
thousand items. The web app's search is separate (see items._search_item_ids).
"""

import asyncio
import difflib
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Item, Tag, item_tags
from .places import Place, Places

MAX_QUERY_WORDS = 12
MAX_DESCRIPTION_CHARS = 1000

_FIELD_WEIGHT = {"name": 1.0, "tag": 0.8, "description": 0.6, "place": 0.5}

EXACT, JOINED, SYNONYM, PARTIAL, TYPO, WEAK = 1.0, 0.95, 0.85, 0.75, 0.7, 0.5

_FILLER = set(
    """a an the my our your his her their is are was were where wheres whats what which who how many much
    do does did i we you me us have has had got own can could would please find locate search show look looking
    need want get put keep kept store stored leave left located location there any some this that these those
    it its of for in on at to from with and or by s thing things stuff item items called named""".split()
)
_PREPOSITIONS = {"for", "of", "in", "on", "at", "from", "with", "to"}
_WHICH_PLACE = re.compile(r"\b(?:which|what)\s+(?:bin|box|room|area|container|drawer|shelf|place)\b")
_UNITS = {"ft", "foot", "inch", "in", "mm", "cm", "m", "oz", "lb", "kg", "g", "ml", "l", "v", "w"}

_IRREGULAR = {
    "knives": "knife", "shelves": "shelf", "scarves": "scarf", "leaves": "leaf", "feet": "foot",
    "mice": "mouse", "axes": "axe", "headaches": "headache", "loaves": "loaf",
}  # fmt: skip

# Words that mean the same thing around the house. Compounds are written
# joined up ("bandaid"), which also covers "band aid" and "band-aid".
_SYNONYMS = [
    "cable cord lead",
    "charger adapter adaptor powersupply powerbrick",
    "tv television telly",
    "flashlight torch",
    "wrench spanner",
    "sellotape scotchtape",
    "bandaid bandage plaster",
    "vacuum hoover",
    "couch sofa settee",
    "fridge refrigerator",
    "stove cooker hob",
    "trash garbage rubbish",
    "duvet comforter",
    "pants trousers",
    "sweater pullover",
    "sneaker trainer",
    "coat jacket",
    "rug carpet",
    "faucet tap",
    "pram stroller buggy",
    "diaper nappy",
    "phone cellphone smartphone",
    "laptop macbook",
    "headphone earphone earbud headset",
    "speaker loudspeaker",
    "photo photograph picture",
    "bike bicycle",
    "toolbox toolkit toolchest",
    "allenkey hexkey allenwrench",
    "boxcutter utilityknife stanleyknife",
    "flashdrive thumbdrive usbstick memorystick usbdrive",
    "medicine medication meds",
    "glasses eyeglass spectacle",
    "suitcase luggage",
    "xmas christmas",
    "gluegun hotglue",
    "umbrella brolly",
    "lamp light",
    "bulb lightbulb",
    "skillet fryingpan",
    "remote clicker",
]


def words(text: str) -> list[str]:
    """Lower-case words, with letters and numbers split ("6ft" -> 6, ft)."""
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c) and c not in "'’")
    return re.findall(r"[^\W\d_]+|\d+", text)


def stem(word: str) -> str:
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("ches", "shes", "xes", "sses")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    if len(word) > 6 and word.endswith("ing"):
        return word[:-3]
    return word


def _build_synonyms() -> dict[str, set[str]]:
    table: dict[str, set[str]] = defaultdict(set)
    for group in _SYNONYMS:
        stems = {stem(w) for w in group.split()}
        for s in stems:
            table[s] |= stems - {s}
    return dict(table)


_SYNONYM_TABLE = _build_synonyms()


def other_names(text: str) -> str:
    """Other words for the things in this text: "cord lead" for "HDMI cable"."""
    stems = [stem(w) for w in words(text)]
    return " ".join(sorted({s for w in _with_joined(stems) for s in _SYNONYM_TABLE.get(w, ())} - set(stems)))


def _with_joined(stems: list[str]) -> set[str]:
    """The words, plus neighbours joined up, so "tool box" meets "toolbox"."""
    return {*stems, *(a + b for a, b in zip(stems, stems[1:]))}


def _similarity(q: str, t: str) -> float:
    """How well one query word matches one stored word, both stemmed."""
    if q == t:
        return EXACT
    if t in _SYNONYM_TABLE.get(q, ()):
        return SYNONYM
    if not (q.isalpha() and t.isalpha()):
        return 0.0
    if not q.isascii():
        # Scripts written without spaces arrive as one long word.
        return PARTIAL if len(q) > 1 and q in t else 0.0
    if len(q) < 3 or len(t) < 3:
        return 0.0

    shorter, longer = sorted((len(q), len(t)))
    if t.startswith(q):
        # One extra letter is usually another word: table/tablet, car/card.
        return PARTIAL if len(q) >= 4 and longer - shorter > 1 else WEAK
    if t.endswith(q) and len(q) >= 5:
        return PARTIAL  # "driver" in "screwdriver"

    if longer - shorter > 2 or shorter < 4:
        return 0.0
    matcher = difflib.SequenceMatcher(None, q, t, autojunk=False)
    if matcher.real_quick_ratio() < 0.75 or matcher.quick_ratio() < 0.75:
        return 0.0
    if _swapped_or_doubled(q, t):
        return TYPO
    ratio = matcher.ratio()
    # Short words one letter apart are mostly different things: hammer/hamper.
    if q[0] == t[0] and ratio >= 0.82 and (longer >= 8 or (longer == 7 and shorter == 6)):
        return TYPO
    return WEAK if ratio >= 0.8 else 0.0


def _swapped_or_doubled(a: str, b: str) -> bool:
    """The two slips that rarely turn one real word into another."""
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]
    return abs(len(a) - len(b)) == 1 and re.sub(r"(.)\1", r"\1", a) == re.sub(r"(.)\1", r"\1", b)


def _name_head(name: str) -> str:
    """The word saying what the item is: "cord" in "HDMI cord, 6ft"."""
    main = re.split(r"[,(;:]| - ", name.strip(" ,(;:-"), maxsplit=1)[0]
    kept = words(main)
    end = next((i for i, w in enumerate(kept) if i and w in _PREPOSITIONS), len(kept))
    major = [w for w in kept[:end] if not _is_minor(w)]
    return stem(major[-1]) if major else ""


def _is_minor(word: str) -> bool:
    return word.isdigit() or len(word) == 1 or word in _UNITS


@dataclass
class Query:
    stems: list[str]
    weights: list[float]
    # The word that says what kind of thing it is: "charger" in "aa battery
    # charger for the camera". Without it, a match is only a suggestion.
    head: int


def parse_query(text: str) -> Query:
    raw = words(_WHICH_PLACE.sub(" ", text.casefold()))[: MAX_QUERY_WORDS * 3]
    kept: list[str] = []
    head_end: Optional[int] = None
    for word in raw:
        if word in _PREPOSITIONS and kept and head_end is None:
            head_end = len(kept)
        if word not in _FILLER:
            kept.append(word)
    if not kept:
        kept, head_end = raw, None
    kept = kept[:MAX_QUERY_WORDS]
    minor = [_is_minor(w) for w in kept]
    before = [i for i in range(min(head_end or len(kept), len(kept))) if not minor[i]]
    head = before[-1] if before else max(len(kept) - 1, 0)
    return Query([stem(w) for w in kept], [0.5 if m else 1.0 for m in minor], head)


def _head_pairs(name: list[str], head: str) -> set[str]:
    """Joined-up words ending in the head, so "toolbox" meets "Tool box"."""
    return {a + b for a, b in zip(name, name[1:]) if b == head}


@dataclass
class Record:
    id: int
    name: str
    description: Optional[str]  # with the brand, model and serial number first
    place: Optional[Place]
    tags: list[str] = field(default_factory=list)


@dataclass
class Hit:
    id: int
    score: float
    confidence: str  # "high" or "medium"; suggestions are "low"
    matched_on: list[str]


@dataclass
class SearchResult:
    matches: list[Hit]
    # Only filled when nothing matched. Never present these as the answer.
    suggestions: list[Hit]
    places: list[Place]


async def _load(session: AsyncSession, workspace_id: int) -> tuple[list[Record], Places]:
    places = await Places.load(session, workspace_id)
    by_id = {p.id: p for p in places.all}
    rows = await session.execute(
        select(
            Item.id, Item.name, Item.description, Item.brand, Item.model, Item.serial_number,
            Item.location_id, Item.checked_out_from_location_id,
        ).where(Item.workspace_id == workspace_id)
    )
    records = {
        row.id: Record(
            row.id,
            row.name,
            " ".join(filter(None, (row.brand, row.model, row.serial_number, row.description))) or None,
            by_id.get(row.location_id or row.checked_out_from_location_id),
        )
        for row in rows
    }
    tag_rows = await session.execute(
        select(item_tags.c.item_id, Tag.name)
        .join(Tag, Tag.id == item_tags.c.tag_id)
        .where(Tag.workspace_id == workspace_id)
    )
    for item_id, name in tag_rows:
        if item_id in records:
            records[item_id].tags.append(name)
    return list(records.values()), places


async def search_items(session: AsyncSession, workspace_id: int, query: str) -> SearchResult:
    records, places = await _load(session, workspace_id)
    # Off the event loop: a large inventory takes long enough to hold up others.
    return await asyncio.to_thread(rank, query, records, places.all)


def rank(text: str, records: list[Record], places: Iterable[Place] = ()) -> SearchResult:
    query = parse_query(text)
    if not query.stems:
        return SearchResult([], [], [])

    # word -> the (item, field) pairs containing it, so each distinct word is
    # compared with the query once.
    postings: dict[str, set[tuple[int, str]]] = defaultdict(set)
    name_stems: list[list[str]] = []
    place_words: dict[int, set[str]] = {}
    stems_of: dict[str, str] = {}

    def stems(value: str) -> list[str]:
        out = []
        for word in words(value):
            if word not in stems_of:
                stems_of[word] = stem(word)
            out.append(stems_of[word])
        return out

    for i, record in enumerate(records):
        name = stems(record.name)
        name_stems.append(name)
        for w in _with_joined(name):
            postings[w].add((i, "name"))
        for tag in record.tags:
            for w in _with_joined(stems(tag)):
                postings[w].add((i, "tag"))
        for w in set(stems((record.description or "")[:MAX_DESCRIPTION_CHARS])):
            postings[w].add((i, "description"))
        if record.place:
            key = id(record.place)
            if key not in place_words:
                place_words[key] = {w for p in record.place.chain for w in _with_joined(stems(p.name))}
            for w in place_words[key]:
                postings[w].add((i, "place"))

    n = len(query.stems)
    # item -> per query word: (weighted score, plain score, field)
    best: dict[int, list[tuple[float, float, str]]] = {}

    def credit(q_index: int, word: str, score: float) -> None:
        for i, field_name in postings[word]:
            if field_name in ("description", "place") and score < SYNONYM:
                continue
            slots = best.setdefault(i, [(0.0, 0.0, "")] * n)
            weighted = score * _FIELD_WEIGHT[field_name]
            if weighted > slots[q_index][0]:
                slots[q_index] = (weighted, score, field_name)

    close_words: set[str] = set()
    for q_index, q in enumerate(query.stems):
        for word in list(postings):
            score = _similarity(q, word)
            if score:
                if score >= SYNONYM:
                    close_words.add(word)
                credit(q_index, word, score)
    for q_index in range(n - 1):
        joined = query.stems[q_index] + query.stems[q_index + 1]
        for word in {joined, *_SYNONYM_TABLE.get(joined, ())}:
            if word in postings:
                score = JOINED if word == joined else SYNONYM
                close_words.add(word)
                credit(q_index, word, score)
                credit(q_index + 1, word, score)

    total = sum(query.weights)
    matches, suggestions = [], []
    for i, slots in best.items():
        found = [plain >= TYPO for _, plain, _ in slots]
        coverage = sum(w for w, ok in zip(query.weights, found) if ok) / total
        score = sum(w * s[0] for w, s in zip(query.weights, slots)) / total
        fields = [f for f in _FIELD_WEIGHT if any(ok and s[2] == f for ok, s in zip(found, slots))]
        name = name_stems[i]
        if name == query.stems:
            score += 1
        # Among equals, the shorter name is the closer one.
        score += 0.1 * min(1.0, n / max(len(name), 1))
        # Asked for a drill, a drill beats drill bits.
        head = _name_head(records[i].name)
        is_the_thing = not close_words.isdisjoint({head, *_head_pairs(name, head)})
        if is_the_thing:
            score += 0.2

        if coverage == 1 or (found[query.head] and coverage > 0.6):
            # A synonym on its own can be a different sense of the word.
            sure = (
                coverage == 1
                and is_the_thing
                and all(s[1] >= SYNONYM and s[2] in ("name", "tag") for s in slots)
                and any(s[1] >= JOINED for s in slots)
            )
            matches.append(Hit(records[i].id, score, "high" if sure else "medium", fields))
        elif any(s[2] in ("name", "tag") for s in slots) and (
            found[query.head] or sum(s[1] for s in slots) / n >= WEAK
        ):
            near = [f for f in _FIELD_WEIGHT if any(s[2] == f for s in slots)]
            suggestions.append(Hit(records[i].id, score, "low", near))

    def order(hits: list[Hit]) -> list[Hit]:
        return sorted(hits, key=lambda h: (-round(h.score, 6), h.id))

    named = [p for p in places if set(query.stems) <= set(stems(p.name))]
    return SearchResult(order(matches), [] if matches else order(suggestions), named)


def name_key(name: str) -> tuple[str, ...]:
    """Equal for two names that read the same: "HDMI cords, 6ft" and "hdmi
    cord 6 ft". Synonyms don't count, since an import may skip duplicates."""
    return tuple(sorted(map(stem, words(name))))


def lookalike(place: Place, places: Iterable[Place]) -> Optional[Place]:
    """An existing place this new one may be a misspelling of."""
    new = [stem(w) for w in words(place.name)]
    for other in places:
        old = [stem(w) for w in words(other.name)]
        if other.id is None or other.type != place.type or len(old) != len(new) or not new:
            continue
        if all(_similarity(a, b) >= WEAK or _similarity(b, a) >= WEAK for a, b in zip(new, old)):
            return other
    return None


async def names_in_use(session: AsyncSession, workspace_id: int) -> dict[tuple[str, ...], list[Record]]:
    records, _ = await _load(session, workspace_id)
    index: dict[tuple[str, ...], list[Record]] = defaultdict(list)
    for record in records:
        # A name with no words in it (say, an emoji) isn't comparable.
        if key := name_key(record.name):
            index[key].append(record)
    return index
