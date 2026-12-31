"""What every PDF we make shares: our font, and fallbacks for letters it lacks."""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from fontTools.ttLib import TTFont
from fpdf import FPDF
from fpdf.enums import XPos, YPos

FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"
# For letters our own font doesn't have. Installed by the Dockerfile; without
# them those letters print as a box.
FALLBACK_FONTS = {
    "dejavu": Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),  # Greek, Cyrillic, symbols
    "droid": Path("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"),  # Chinese, Japanese, Korean
}

INK = (0, 0, 0)
MUTED = (95, 95, 95)


def clean(value: Optional[str]) -> str:
    """One line, without characters that can't be printed."""
    return "".join(c if c.isprintable() else " " for c in " ".join((value or "").split())).strip()


@lru_cache(maxsize=None)
def _letters(path: Path) -> frozenset[int]:
    with TTFont(path, lazy=True) as font:
        return frozenset(font.getBestCmap())


class Pdf(FPDF):
    def __init__(self, page, text: str):
        """`page` is a size fpdf2 knows, or (width, height) in millimetres.
        `text` is everything that will be printed, to pick fonts from."""
        super().__init__(format=page)
        self.c_margin = 0  # text lines up with rules and photos
        self.set_auto_page_break(False)
        self.set_creator("Binventory")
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
