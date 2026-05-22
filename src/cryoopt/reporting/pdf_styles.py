"""Embedded ReportLab fonts and escaped, bounded PDF presentation styles."""

from importlib.resources import files
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph


def report_styles() -> dict[str, Any]:
    fonts = files("reportlab").joinpath("fonts")
    if "CryoReport" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("CryoReport", str(fonts.joinpath("Vera.ttf"))))
        pdfmetrics.registerFont(
            TTFont("CryoReportBold", str(fonts.joinpath("VeraBd.ttf")))
        )
    base = ParagraphStyle(
        "body",
        fontName="CryoReport",
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#203243"),
        spaceAfter=5,
        splitLongWords=True,
        allowWidows=False,
        allowOrphans=False,
    )
    return {
        "body": base,
        "small": ParagraphStyle(
            "small", parent=base, fontSize=6.5, leading=8.5, spaceAfter=2
        ),
        "caption": ParagraphStyle(
            "caption",
            parent=base,
            fontSize=6.5,
            leading=8.5,
            spaceAfter=2,
            keepWithNext=False,
        ),
        "title": ParagraphStyle(
            "title",
            parent=base,
            fontName="CryoReportBold",
            fontSize=24,
            leading=29,
            spaceAfter=12,
        ),
        "heading": ParagraphStyle(
            "heading",
            parent=base,
            fontName="CryoReportBold",
            fontSize=15,
            leading=19,
            spaceAfter=10,
            keepWithNext=True,
        ),
        "subheading": ParagraphStyle(
            "subheading",
            parent=base,
            fontName="CryoReportBold",
            fontSize=10,
            leading=14,
            spaceBefore=8,
            spaceAfter=5,
            keepWithNext=True,
        ),
        "status": ParagraphStyle(
            "status",
            parent=base,
            fontSize=7,
            leading=10,
            backColor=colors.HexColor("#edf2f5"),
            borderPadding=5,
            spaceAfter=8,
        ),
    }


def paragraph(text: str, style: Any) -> Any:
    supported = pdfmetrics.getFont(style.fontName).face.charToGlyph
    rendered = "".join(
        char if ord(char) in supported or char in "\n\t" else f"[U+{ord(char):04X}]"
        for char in text
    )
    return Paragraph(escape(rendered).replace("\n", "<br/>"), style)
