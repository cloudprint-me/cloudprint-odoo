import re
import unicodedata
from ctypes import CDLL, POINTER, byref, c_int, c_uint32, c_void_p
from ctypes.util import find_library
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..locales import catalog


@lru_cache(maxsize=1)
def _bidi():
    lib = CDLL(find_library("fribidi") or "libfribidi.so.0")
    fn = lib.fribidi_log2vis
    fn.argtypes = [
        POINTER(c_uint32),
        c_int,
        POINTER(c_uint32),
        POINTER(c_uint32),
        c_void_p,
        c_void_p,
        c_void_p,
    ]
    return fn


def _text(text: str) -> str:
    if any(unicodedata.bidirectional(c) in {"AL", "R"} for c in text):
        points = c_uint32 * len(text)
        result = points()
        direction = c_uint32(0x40)  # FRIBIDI_PAR_ON: determine paragraph direction.
        _bidi()(points(*map(ord, text)), len(text), byref(direction), result, None, None, None)
        text = "".join(map(chr, result))
    return re.sub(
        r"([\u2e80-\ua4cf\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]+)",
        r'<font name="CPCjk">\1</font>',
        escape(text),
    )


def _register_fonts() -> None:
    if "CPCjk" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(
            TTFont("CPCjk", str(Path(__file__).parent / "fonts/wqy-microhei.ttc"), subfontIndex=0)
        )

    fonts = Path("/usr/share/fonts/truetype/dejavu")
    for name, file_name in (("CPRegular", "DejaVuSans.ttf"), ("CPBold", "DejaVuSans-Bold.ttf")):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(fonts / file_name)))


def _table(
    width: float,
    labels: dict[str, str],
    rows: list[tuple[str, str, str]],
    regular: ParagraphStyle,
    bold: ParagraphStyle,
) -> Table:
    number = ParagraphStyle("quantity", parent=regular, alignment=TA_RIGHT)

    def cell(value: str, style=regular) -> Paragraph:
        return Paragraph(_text(value), style)

    data = [
        [
            cell(labels["item"], bold),
            cell(labels["sku"], bold),
            cell(labels["qty"], ParagraphStyle("amount_header", parent=bold, alignment=TA_RIGHT)),
        ]
    ]
    data.extend([cell(name), cell(sku), cell(quantity, number)] for name, sku, quantity in rows)
    table = Table(
        data,
        colWidths=[width * 0.56, width * 0.22, width * 0.22],
        repeatRows=1,
        splitInRow=1,
        hAlign="LEFT",
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eaf3f9")),
                ("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.HexColor("#ccdae4")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )

    return table


def _footer(canvas, document) -> None:
    canvas.saveState()
    canvas.setFont("CPRegular", 8)
    canvas.setFillColor(colors.HexColor("#536779"))
    canvas.drawString(16 * mm, 9 * mm, "CloudPrint · Odoo")
    canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, str(document.page))
    canvas.restoreState()


def build_slip(
    reference: str, rows: list[tuple[str, str, str]], lang: str = "ru", *, test: bool = False
) -> bytes:
    _register_fonts()
    labels = catalog(lang)
    heading = labels["testPage" if test else "slip"]
    subtitle = labels["testPrinter" if test else "delivery"] + " · " + reference
    stream = BytesIO()
    doc = SimpleDocTemplate(
        stream,
        pagesize=A4,
        invariant=1,
        title=f"{heading} — {reference}",
        author="CloudPrint",
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=18 * mm,
    )
    ink = colors.HexColor("#202b35")
    regular = ParagraphStyle(
        "cell",
        fontName="CPRegular",
        fontSize=10,
        leading=14,
        textColor=ink,
        alignment=TA_RIGHT if lang == "ar" else 0,
    )
    bold = ParagraphStyle("column", parent=regular, fontName="CPBold")
    title = ParagraphStyle("title", parent=bold, fontSize=24, leading=30)

    content = [Paragraph(_text(heading), title), Spacer(1, 3 * mm), Paragraph(_text(subtitle), regular)]
    if not test:
        content.extend([Spacer(1, 7 * mm), _table(doc.width, labels, rows, regular, bold)])
    doc.build(content, onFirstPage=_footer, onLaterPages=_footer)
    return stream.getvalue()
