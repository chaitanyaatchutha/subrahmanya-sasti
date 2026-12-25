"""Draw mixed Telugu + English text on a ReportLab canvas.

Telugu is shaped with HarfBuzz and drawn as vector outlines, so conjuncts and
vowel signs come out correctly. English and digits use Helvetica.
"""
import os
import re
import unicodedata

import uharfbuzz as hb
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import FILL_NON_ZERO

FONT_PATH = os.path.join(os.path.dirname(__file__), "static", "fonts", "NotoSansTelugu-Regular.ttf")
LATIN_FONT = "Helvetica"
# A Telugu run: Telugu characters, joiners, and spaces between Telugu words.
TELUGU_RUN = re.compile("([\u0c00-\u0c7f\u200c\u200d]+(?: +[\u0c00-\u0c7f\u200c\u200d]+)*)")

_tt = TTFont(FONT_PATH)
_glyphs = _tt.getGlyphSet()
_order = _tt.getGlyphOrder()
_upem = _tt["head"].unitsPerEm
_hb_font = hb.Font(hb.Face(hb.Blob.from_file_path(FONT_PATH)))


class _PathPen(BasePen):
    def __init__(self, path, x, y, scale):
        super().__init__(_glyphs)
        self.path, self.x, self.y, self.s = path, x, y, scale

    def _pt(self, p):
        return self.x + p[0] * self.s, self.y + p[1] * self.s

    def _moveTo(self, p):
        self.path.moveTo(*self._pt(p))

    def _lineTo(self, p):
        self.path.lineTo(*self._pt(p))

    def _curveToOne(self, a, b, c):
        self.path.curveTo(*self._pt(a), *self._pt(b), *self._pt(c))

    def _closePath(self):
        self.path.close()


def _shape(text):
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(_hb_font, buf)
    return list(zip(buf.glyph_infos, buf.glyph_positions))


def _runs(text):
    for i, part in enumerate(TELUGU_RUN.split(unicodedata.normalize("NFC", text))):
        if part:
            yield i % 2 == 1, part


def text_width(text, size):
    total = 0
    for is_telugu, part in _runs(text):
        if is_telugu:
            total += sum(p.x_advance for _, p in _shape(part)) * size / _upem
        else:
            total += stringWidth(part, LATIN_FONT, size)
    return total


def draw_text(pdf, x, y, text, size, bold=False):
    scale = size / _upem
    latin = "Helvetica-Bold" if bold else LATIN_FONT
    pdf.saveState()
    pdf.setLineWidth(size * 0.03)  # thickness of the bold effect
    for is_telugu, part in _runs(text):
        if not is_telugu:
            pdf.setFont(latin, size)
            pdf.drawString(x, y, part)
            x += stringWidth(part, latin, size)
            continue
        path = pdf.beginPath()
        for info, pos in _shape(part):
            pen = _PathPen(path, x + pos.x_offset * scale, y + pos.y_offset * scale, scale)
            _glyphs[_order[info.codepoint]].draw(pen)
            x += pos.x_advance * scale
        pdf.drawPath(path, stroke=int(bold), fill=1, fillMode=FILL_NON_ZERO)
    pdf.restoreState()


def fit(text, max_width, size):
    """Shorten text to max_width without cutting a Telugu syllable in half."""
    text = unicodedata.normalize("NFC", text or "")
    if text_width(text, size) <= max_width:
        return text
    cuts = [
        i for i in range(1, len(text))
        if not unicodedata.category(text[i]).startswith("M")
        and text[i] not in "\u200c\u200d"
        and text[i - 1] not in "\u0c4d\u200d"
    ]
    for i in reversed(cuts):
        short = text[:i].rstrip() + "..."
        if text_width(short, size) <= max_width:
            return short
    return "..."
