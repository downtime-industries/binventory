"""Lays out a sheet of QR labels. See labels.py for what goes on them."""

import io
from dataclasses import dataclass

import segno

from .pdf import MUTED, Pdf, clean

INCH = 25.4
LETTER = (8.5 * INCH, 11 * INCH)
A4 = (210.0, 297.0)
PADDING = 3.0
LINE_HEIGHT = 0.3528 * 1.15  # millimetres per point of type


@dataclass(frozen=True)
class Sheet:
    """A sheet of stickers, in millimetres. `step` is from one label's top
    left corner to the next one's."""

    name: str
    page: tuple[float, float]
    columns: int
    rows: int
    size: tuple[float, float]
    corner: tuple[float, float]
    step: tuple[float, float]

    @property
    def per_sheet(self) -> int:
        return self.columns * self.rows


SHEETS = {
    "avery-5160": Sheet(
        "small, 30 a sheet (Avery 5160 or 8160)",
        LETTER, 3, 10, (2.625 * INCH, INCH), (0.1875 * INCH, 0.5 * INCH), (2.75 * INCH, INCH),
    ),
    "avery-5163": Sheet(
        "medium, 10 a sheet (Avery 5163 or 8163)",
        LETTER, 2, 5, (4 * INCH, 2 * INCH), (0.15625 * INCH, 0.5 * INCH), (4.1875 * INCH, 2 * INCH),
    ),
    "avery-5164": Sheet(
        "large, 6 a sheet (Avery 5164 or 8164)",
        LETTER, 2, 3, (4 * INCH, 10 / 3 * INCH), (0.15625 * INCH, 0.5 * INCH), (4.1875 * INCH, 10 / 3 * INCH),
    ),
    "avery-l7160": Sheet(
        "A4, 21 a sheet (Avery L7160)",
        A4, 3, 7, (63.5, 38.1), (7.25, 15.15), (66.0, 38.1),
    ),
}


@dataclass
class Label:
    name: str
    inside: str  # where it is, e.g. "Garage > Shelf 2"
    url: str


def _fit(pdf: Pdf, text: str, width: float, room: float, largest: int, smallest: int, bold: bool) -> tuple[str, int]:
    """The largest type that fits, and the text, shortened if none does."""
    for size in range(largest, smallest - 1, -1):
        pdf.style(size, bold=bold)
        whole_words = max(map(pdf.get_string_width, text.split() or [""])) <= width
        if (whole_words or size == smallest) and pdf.block_height(width, text, size * LINE_HEIGHT) <= room + 0.01:
            return text, size
    text = text[:300]
    while len(text) > 1:
        text = text[:-1].rstrip()
        if pdf.block_height(width, text + "…", smallest * LINE_HEIGHT) <= room + 0.01:
            break
    return text + "…", smallest


def _label(pdf: Pdf, label: Label, sheet: Sheet, x: float, y: float) -> None:
    width, height = sheet.size
    side = min(height - 2 * PADDING, width * 0.45)
    code = io.BytesIO()
    # Scaled up here because some viewers blur small images.
    segno.make(label.url, error="m", micro=False).save(code, kind="png", scale=10, border=0)
    pdf.image(code, x=x + PADDING, y=y + (height - side) / 2, w=side, h=side)

    # The gap is also the blank edge a scanner needs around the code.
    left = x + PADDING + side + 4
    room = x + width - PADDING - left
    big = height > 45

    inside, inside_height = clean(label.inside), 0.0
    if inside:
        small = 11 if big else 8
        lines = 2 if height > 30 else 1
        inside, small = _fit(pdf, inside, room, lines * small * LINE_HEIGHT, small, 7, False)
        inside_height = pdf.block_height(room, inside, small * LINE_HEIGHT) + 0.8

    tall = height - 2 * PADDING - inside_height
    name, size = _fit(pdf, clean(label.name) or "Unnamed", room, tall, 30 if big else 16, 8, True)
    pdf.style(size, bold=True)
    name_height = pdf.block_height(room, name, size * LINE_HEIGHT)
    top = y + (height - name_height - inside_height) / 2
    end = pdf.write_block(left, top, room, name, size * LINE_HEIGHT)
    if inside:
        pdf.style(small, MUTED)
        pdf.write_block(left, end + 0.8, room, inside, small * LINE_HEIGHT)


def render(labels: list[Label], sheet: Sheet, skip: int = 0, outlines: bool = False) -> bytes:
    """`skip` leaves that many places empty, for a sheet that's partly used."""
    pdf = Pdf(sheet.page, "…" + "".join(clean(label.name) + clean(label.inside) for label in labels))
    pdf.set_title("Labels")
    pdf.set_margins(0, 0)
    for i, label in enumerate(labels, start=skip):
        spot = i % sheet.per_sheet
        if spot == 0 or i == skip:
            pdf.add_page()
        x = sheet.corner[0] + spot % sheet.columns * sheet.step[0]
        y = sheet.corner[1] + spot // sheet.columns * sheet.step[1]
        if outlines:
            pdf.set_draw_color(190)
            pdf.set_line_width(0.15)
            pdf.rect(x, y, *sheet.size)
        _label(pdf, label, sheet, x, y)
    return bytes(pdf.output())
