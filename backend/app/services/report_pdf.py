"""Lays out the insurance report as a PDF. See report.py for what goes in it."""

import io
import itertools
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Optional

from fontTools.ttLib import TTFont
from fpdf import FPDF
from fpdf.enums import XPos, YPos
from PIL import Image, ImageOps

FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"
# For letters our own font doesn't have. Installed by the Dockerfile; without
# them those letters print as a box.
FALLBACK_FONTS = {
    "dejavu": Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),  # Greek, Cyrillic, symbols
    "droid": Path("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"),  # Chinese, Japanese, Korean
}

# US Letter, in millimetres.
MARGIN = 16.0
PHOTO = 30.0
SMALL_PHOTO = 20.0
GAP = 5.0
COST_WIDTH = 42.0

INK = (0, 0, 0)
MUTED = (95, 95, 95)
LINE = (205, 205, 205)

MAX_DESCRIPTION = 600
NO_PLACE = "No place set"


@dataclass
class ReportItem:
    name: str
    section: str
    place: str = ""
    quantity: int = 1
    cost: float = 0.0
    brand: Optional[str] = None
    model: Optional[str] = None
    serial_number: Optional[str] = None
    purchase_date: Optional[date] = None
    warranty_until: Optional[date] = None
    description: Optional[str] = None
    photo_keys: list[str] = field(default_factory=list)

    @property
    def total(self) -> float:
        return self.quantity * self.cost


@dataclass
class Report:
    items: list[ReportItem]
    day: date
    prepared_for: Optional[str] = None
    address: Optional[str] = None
    policy_number: Optional[str] = None
    scope: Optional[str] = None
    min_cost: Optional[float] = None
    photos_left_out: int = 0


def _money(value: float) -> str:
    return f"${value:,.2f}"


def _day(value: date) -> str:
    return f"{value:%b} {value.day}, {value.year}"


def _plural(count: int, noun: str) -> str:
    return f"{count:,} {noun}{'' if count == 1 else 's'}"


def _clean(value: Optional[str]) -> str:
    """One line, without characters that can't be printed."""
    return "".join(c if c.isprintable() else " " for c in " ".join((value or "").split())).strip()


@lru_cache(maxsize=None)
def _letters(path: Path) -> frozenset[int]:
    with TTFont(path, lazy=True) as font:
        return frozenset(font.getBestCmap())


class _Pdf(FPDF):
    def __init__(self, day: date, text: str):
        super().__init__(format="letter")
        self.day = day
        self.set_margins(MARGIN, MARGIN)
        self.c_margin = 0  # text lines up with rules and photos
        self.set_auto_page_break(False)
        regular = FONT_DIR / "HankenGrotesk-Regular.ttf"
        self.add_font("hanken", "", regular)
        self.add_font("hanken", "B", FONT_DIR / "HankenGrotesk-SemiBold.ttf")
        # They're large, so only when something needs them.
        missing = set(map(ord, text)) - _letters(regular)
        fallbacks = []
        for name, path in FALLBACK_FONTS.items():
            if path.exists() and missing & _letters(path):
                self.add_font(name, "", path)
                fallbacks.append(name)
                missing -= _letters(path)
        if fallbacks:
            self.set_fallback_fonts(fallbacks, exact_match=False)

    @property
    def bottom(self) -> float:
        return self.h - MARGIN - 6

    def footer(self) -> None:
        self.set_y(-MARGIN)
        self.style(8, MUTED)
        self.cell(self.epw, 4, f"Home inventory, {_day(self.day)}. Page {self.page_no()} of {{nb}}.")

    def style(self, size: float, color=INK, bold: bool = False) -> None:
        self.set_font("hanken", "B" if bold else "", size)
        self.set_text_color(*color)

    def _render_styled_text_line(self, *args, **kwargs):
        # fpdf2 doesn't switch back after a line that ends in a fallback font,
        # which garbles the next one. This makes every line set its own font.
        self.current_font_is_set_on_page = False
        return super()._render_styled_text_line(*args, **kwargs)

    def write_block(self, x: float, y: float, width: float, text: str, height: float, align: str = "L") -> float:
        """Wraps `text` into a column and returns where it ended."""
        self.set_xy(x, y)
        self.multi_cell(width, height, text, align=align, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        return self.get_y()

    def block_height(self, width: float, text: str, height: float) -> float:
        return self.multi_cell(width, height, text, dry_run=True, output="HEIGHT")

    def rule(self, y: float, color=LINE) -> None:
        self.set_draw_color(*color)
        self.set_line_width(0.2)
        self.line(MARGIN, y, self.w - MARGIN, y)


def _to_jpeg(data: bytes) -> Optional[tuple[bytes, int, int]]:
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format == "JPEG" and image.mode in ("RGB", "L"):
                return data, image.width, image.height
            # A see-through background would print black.
            layer = ImageOps.exif_transpose(image).convert("RGBA")
            flat = Image.new("RGB", layer.size, "white")
            flat.paste(layer, mask=layer.getchannel("A"))
            out = io.BytesIO()
            flat.save(out, "JPEG", quality=85)
            return out.getvalue(), *flat.size
    except Exception:
        return None


def _place_photo(pdf: _Pdf, photo: tuple[bytes, int, int], x: float, y: float, box: float) -> None:
    data, width, height = photo
    scale = box / max(width, height)
    pdf.image(io.BytesIO(data), x=x, y=y, w=width * scale, h=height * scale)


def _details(item: ReportItem) -> list[tuple[str, str]]:
    pairs = [
        ("Brand", _clean(item.brand)),
        ("Model", _clean(item.model)),
        ("Serial number", _clean(item.serial_number)),
        ("Bought", _day(item.purchase_date) if item.purchase_date else ""),
        ("Warranty ends", _day(item.warranty_until) if item.warranty_until else ""),
    ]
    return [(label, value) for label, value in pairs if value]


def _item(pdf: _Pdf, item: ReportItem, photos: list[tuple[bytes, int, int]], draw: bool, top: float) -> float:
    """Draws one item, or with `draw` off only works out how tall it is.
    Returns its height."""
    left = MARGIN + (PHOTO + GAP if photos else 0)
    width = pdf.w - MARGIN - left
    y = top + 3.5

    def block(x: float, at: float, w: float, text: str, height: float, align: str = "L") -> float:
        if draw:
            return pdf.write_block(x, at, w, text, height, align)
        return at + pdf.block_height(w, text, height)

    if photos and draw:
        _place_photo(pdf, photos[0], MARGIN, y + 0.8, PHOTO)

    pdf.style(10.5, bold=True)
    cost = _money(item.total) if item.cost > 0 else "No cost"
    name_end = block(left, y, width - COST_WIDTH - GAP, _clean(item.name) or "Unnamed", 5)
    cost_end = block(pdf.w - MARGIN - COST_WIDTH, y, COST_WIDTH, cost, 5, "R")
    pdf.style(8.5, MUTED)
    if item.quantity != 1:
        each = f"{item.quantity:,} at {_money(item.cost)} each" if item.cost > 0 else f"Quantity {item.quantity:,}"
        cost_end = block(pdf.w - MARGIN - COST_WIDTH, cost_end, COST_WIDTH, each, 4.2, "R")
    y = name_end
    if place := _clean(item.place):
        y = block(left, y, width - COST_WIDTH - GAP, place, 4.2)
    y = max(y, cost_end)

    column = (width - GAP) / 2
    pairs = _details(item)
    if pairs:
        y += 1.2
    for start in range(0, len(pairs), 2):
        ends = []
        for i, (label, value) in enumerate(pairs[start : start + 2]):
            x = left + i * (column + GAP)
            pdf.style(8.5, MUTED)
            block(x, y, 24, label, 4.4)
            pdf.style(9)
            ends.append(block(x + 24, y, column - 24, value, 4.4))
        y = max(ends)

    description = _clean(item.description)
    if description:
        if len(description) > MAX_DESCRIPTION:
            description = description[:MAX_DESCRIPTION].rsplit(" ", 1)[0] + "…"
        pdf.style(9)
        y = block(left, y + 1.2, width, description, 4.4)

    if len(photos) > 1:
        y += 2
        if draw:
            for i, photo in enumerate(photos[1:]):
                _place_photo(pdf, photo, left + i * (SMALL_PHOTO + 3), y, SMALL_PHOTO)
        y += SMALL_PHOTO

    if photos:
        y = max(y, top + 3.5 + 0.8 + PHOTO)
    return y + 3.5 - top


def _summary_page(pdf: _Pdf, report: Report, sections: list[tuple[str, list[ReportItem]]]) -> None:
    pdf.add_page()
    pdf.style(26)
    y = pdf.write_block(MARGIN, MARGIN, pdf.epw, "Home inventory", 11) + 5

    facts = [
        ("Prepared for", _clean(report.prepared_for)),
        ("Address", _clean(report.address)),
        ("Policy number", _clean(report.policy_number)),
        ("Date", _day(report.day)),
        ("Covers", _clean(report.scope)),
        ("Leaves out", f"Items that cost less than {_money(report.min_cost)} each" if report.min_cost else ""),
    ]
    for label, value in facts:
        if value:
            pdf.style(10, MUTED)
            pdf.write_block(MARGIN, y, 34, label, 5.5)
            pdf.style(10)
            y = pdf.write_block(MARGIN + 34, y, pdf.epw - 34, value, 5.5)

    items = report.items
    y += 7
    pdf.rule(y, INK)
    y += 5
    third = pdf.epw / 3
    for i, (label, value) in enumerate(
        [
            ("Total cost", _money(sum(item.total for item in items))),
            ("Items", f"{len(items):,}"),
            ("Units", f"{sum(item.quantity for item in items):,}"),
        ]
    ):
        pdf.style(9, MUTED)
        pdf.write_block(MARGIN + i * third, y, third, label, 5)
        pdf.style(18, bold=True)
        pdf.write_block(MARGIN + i * third, y + 5, third, value, 9)
    y += 21

    def header(y: float) -> float:
        pdf.style(9, MUTED)
        pdf.write_block(MARGIN, y, 90, "Place", 5)
        pdf.write_block(pdf.w - MARGIN - 80, y, 30, "Items", 5, "R")
        y = pdf.write_block(pdf.w - MARGIN - 50, y, 50, "Cost", 5, "R") + 1
        pdf.rule(y)
        return y + 1.5

    y = header(y)
    for name, members in sections:
        pdf.style(10)
        height = pdf.block_height(pdf.epw - 85, _clean(name), 5.5)
        if y + height > pdf.bottom:
            pdf.add_page()
            y = header(MARGIN)
            pdf.style(10)
        pdf.write_block(pdf.w - MARGIN - 80, y, 30, f"{len(members):,}", 5.5, "R")
        pdf.write_block(pdf.w - MARGIN - 50, y, 50, _money(sum(item.total for item in members)), 5.5, "R")
        y = pdf.write_block(MARGIN, y, pdf.epw - 85, _clean(name), 5.5) + 1

    notes = ["Costs are what the owner entered, not an appraisal or today's price to replace them."]
    without_cost = sum(item.cost <= 0 for item in items)
    if without_cost:
        has = "has" if without_cost == 1 else "have"
        notes.append(f"{_plural(without_cost, 'item')} {has} no cost, so the total leaves {'it' if without_cost == 1 else 'them'} out.")
    if report.photos_left_out:
        is_are = "is" if report.photos_left_out == 1 else "are"
        notes.append(f"{_plural(report.photos_left_out, 'photo')} {is_are} not shown in this report.")
    pdf.style(9, MUTED)
    text = " ".join(notes)
    y += 5
    if y + pdf.block_height(pdf.epw, text, 4.6) > pdf.bottom:
        pdf.add_page()
        y = MARGIN
        pdf.style(9, MUTED)
    pdf.write_block(MARGIN, y, pdf.epw, text, 4.6)


def render(report: Report, photo_files: dict[str, bytes]) -> bytes:
    ordered = sorted(
        report.items,
        key=lambda i: (i.section == NO_PLACE, i.section.casefold(), i.section, i.place.casefold(), i.name.casefold()),
    )
    sections = [(name, list(group)) for name, group in itertools.groupby(ordered, key=lambda i: i.section)]

    # What decides which fonts are needed.
    text = "".join(
        _clean(value)
        for value in itertools.chain(
            (report.prepared_for, report.address, report.policy_number, report.scope),
            *((i.name, i.place, i.section, i.brand, i.model, i.serial_number, i.description) for i in report.items),
        )
    )
    pdf = _Pdf(report.day, text)
    pdf.set_title("Home inventory")
    pdf.set_creator("Binventory")
    _summary_page(pdf, report, sections)

    pdf.add_page()
    y = MARGIN
    for name, members in sections:
        for i, item in enumerate(members):
            photos = [photo for key in item.photo_keys if key in photo_files and (photo := _to_jpeg(photo_files[key]))]
            height = _item(pdf, item, photos, draw=False, top=0)
            pdf.style(14, bold=True)
            heading = pdf.block_height(pdf.epw - COST_WIDTH - GAP, _clean(name), 7) + 9 if i == 0 else 0
            if y > MARGIN and y + heading + height > pdf.bottom:
                pdf.add_page()
                y = MARGIN
            if i == 0:
                y += 5 if y > MARGIN else 0
                pdf.style(14, bold=True)
                end = pdf.write_block(MARGIN, y, pdf.epw - COST_WIDTH - GAP, _clean(name), 7)
                pdf.style(10, MUTED)
                pdf.write_block(pdf.w - MARGIN - COST_WIDTH, y, COST_WIDTH, _money(sum(m.total for m in members)), 7, "R")
                y = end + 2
                pdf.rule(y, INK)
            elif y > MARGIN:
                pdf.rule(y)
            y += _item(pdf, item, photos, draw=True, top=y)
    return bytes(pdf.output())
