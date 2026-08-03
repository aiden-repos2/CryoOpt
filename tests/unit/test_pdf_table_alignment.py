"""Check pagination in memory."""

from io import BytesIO
from typing import Any

import pytest


def _text(cell: Any) -> str:
    if isinstance(cell, (list, tuple)):
        return "".join(_text(item) for item in cell)
    return cell if isinstance(cell, str) else str(cell.getPlainText())


def _pages(table: Any, canvas: Any, width: float, height: float) -> list[Any]:
    pages: list[Any] = []
    for _ in range(30):
        _, actual_height = table.wrapOn(canvas, width, height)
        if actual_height <= height:
            return [*pages, table]
        pieces = table.splitOn(canvas, width, height)
        assert len(pieces) == 2, "The table must split instead of dropping content"
        first, table = pieces
        assert first.wrapOn(canvas, width, height)[1] <= height
        pages.append(first)
    pytest.fail("Table continuations did not finish within 30 pages")


@pytest.mark.parametrize("in_row", (False, True), ids=("ordinary", "in-row"))
def test_all_table_continuations_keep_alignment_headers_widths_and_content(
    in_row: bool,
) -> None:
    pytest.importorskip("reportlab")
    from reportlab.pdfgen.canvas import Canvas

    from cryoopt.reporting.pdf_styles import paragraph, report_styles
    from cryoopt.reporting.pdf_tables import _table

    style = report_styles()["small"]
    headers = ("Source", "Displayed item", "RFC6901 path")
    tokens = [f"item-{index:03d}" for index in range(80)]
    rows = [[paragraph(text, style) for text in headers]]
    if in_row:
        rows.append(
            [
                paragraph("source-long", style),
                paragraph("\n".join(tokens), style),
                paragraph("/audit/long", style),
            ]
        )
    else:
        rows.extend(
            [
                paragraph(f"source-{index:03d}", style),
                paragraph(token, style),
                paragraph(f"/audit/{index:03d}", style),
            ]
            for index, token in enumerate(tokens)
        )
    widths = [40.0, 270.0, 140.0]
    table = _table(rows, widths)
    canvas = Canvas(BytesIO())
    pages = _pages(table, canvas, sum(widths) + 12, 100)
    assert len(pages) >= 3
    data_rows = []
    for page in pages:
        assert page.hAlign == "LEFT"
        assert page.splitInRow == 1
        assert page.repeatRows == 1
        assert page._colWidths == widths
        assert tuple(_text(cell) for cell in page._cellvalues[0]) == headers
        data_rows.extend(page._cellvalues[1:])
    displayed = "".join(_text(row[1]) for row in data_rows)
    assert displayed == "".join(tokens)
    if in_row:
        assert all(len(page._cellvalues) == 2 for page in pages)
        assert "".join(_text(row[0]) for row in data_rows) == "source-long"
        assert "".join(_text(row[2]) for row in data_rows) == "/audit/long"
    else:
        assert [_text(row[0]) for row in data_rows] == [
            f"source-{index:03d}" for index in range(80)
        ]
        assert [_text(row[2]) for row in data_rows] == [
            f"/audit/{index:03d}" for index in range(80)
        ]


def test_unsplit_table_keeps_original_rows_and_column_widths() -> None:
    pytest.importorskip("reportlab")
    from reportlab.pdfgen.canvas import Canvas

    from cryoopt.reporting.pdf_styles import paragraph, report_styles
    from cryoopt.reporting.pdf_tables import _table

    authored = [["Source", "Value"], ["S1", "first"], ["S2", "second"]]
    style = report_styles()["small"]
    rows = [[paragraph(value, style) for value in row] for row in authored]
    widths = [120.0, 220.0]
    table = _table(rows, widths)
    assert _pages(table, Canvas(BytesIO()), sum(widths) + 12, 1000) == [table]
    assert table.hAlign == "LEFT"
    assert table._colWidths == widths
    assert [[_text(cell) for cell in row] for row in table._cellvalues] == authored
