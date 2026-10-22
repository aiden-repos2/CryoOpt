"""Paginated tables retain every cell and its explicit audit identifier."""

from typing import Any

from reportlab.lib import colors
from reportlab.platypus import CondPageBreak, LongTable, TableStyle

from cryoopt.reporting.audit_layout import audit_layout
from cryoopt.reporting.document import ReportDocument
from cryoopt.reporting.pdf_styles import paragraph
from cryoopt.visualization.view_types import ViewSpec


class _AlignedLongTable(LongTable):  # type: ignore[misc]
    """Keep in-row continuations aligned with their parent table."""

    def onSplit(self, table: Any, byRow: int = 1) -> None:
        table.hAlign = self.hAlign


def _table(rows: list[list[Any]], widths: list[float]) -> Any:
    table = _AlignedLongTable(
        rows, colWidths=widths, repeatRows=1, hAlign="LEFT", splitInRow=1
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e3ebf1")),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.white, colors.HexColor("#f6f8fa")],
                ),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.HexColor("#9faebc")),
            ]
        )
    )
    return table


def view_table(view: ViewSpec, styles: dict[str, Any], width: float) -> list[Any]:
    # Reserve a table opening without keeping the whole paginated table together.
    result = [CondPageBreak(100), paragraph(view.title, styles["subheading"])]
    result.append(paragraph(f"Table: {view.view_id}", styles["caption"]))
    if not view.rows:
        return [
            *result,
            paragraph("No entries in this result.", styles["body"]),
        ]
    if view.view_id.startswith("summary-"):
        rows = [[paragraph(column.label, styles["small"]) for column in view.columns]]
        rows.extend(
            [paragraph(cell.display_text, styles["small"]) for cell in row.cells]
            for row in view.rows
        )
        result.append(_table(rows, [width / len(view.columns)] * len(view.columns)))
        result.extend(paragraph(notice, styles["body"]) for notice in view.notices)
        return result
    rows = [
        [paragraph(text, styles["small"]) for text in ("Source item", "Value", "Unit")]
    ]
    for index, row in enumerate(view.rows):
        for column, cell in zip(view.columns, row.cells, strict=True):
            label = (
                f"[r{index + 1}] "
                + cell.source.path.removeprefix("/input/calculation_scenario_snapshot/")
                if view.kind == "table"
                else f"{row.row_id} / {column.label}"
            )
            value = cell.display_text
            if cell.statuses:
                value += "\n" + "; ".join(
                    f"{tag.name}: {tag.value}" for tag in cell.statuses
                )
            if cell.diagnostic_codes:
                value += "\nDiagnostics: " + ", ".join(cell.diagnostic_codes)
            rows.append(
                [
                    paragraph(label, styles["small"]),
                    paragraph(value, styles["small"]),
                    paragraph(cell.display_unit or "-", styles["small"]),
                ]
            )
    result.append(_table(rows, [width * 0.49, width * 0.42, width * 0.09]))
    for notice in view.notices:
        result.append(paragraph(notice, styles["body"]))
    return result


def audit_table(
    document: ReportDocument, styles: dict[str, Any], width: float
) -> list[Any]:
    source_names = {
        source.checksum: f"S{index + 1}"
        for index, source in enumerate(document.sources)
    }
    result = [
        paragraph(
            "All tables identify source fields directly. For figures and statuses, "
            "the item column identifies the shared presentation cell. "
            "Unsupported font glyphs are shown explicitly as [U+XXXX].",
            styles["body"],
        )
    ]
    for source in document.sources:
        result.append(
            paragraph(
                f"{source_names[source.checksum]} = {source.checksum}",
                styles["small"],
            )
        )
    layout = audit_layout(document)
    path_prefixes = dict(layout.path_prefixes)
    item_prefixes = dict(layout.item_prefixes)
    result.append(
        paragraph(
            "Lossless abbreviations: P prefixes expand result paths; I prefixes "
            "expand presentation item IDs. Append the displayed suffix to its prefix. "
            "Within braces, choose each alternative separated by | in turn. "
            "Shared source pointers appear once with all their exact item bindings.",
            styles["body"],
        )
    )
    aliases = [
        [paragraph(label, styles["small"]) for label in ("Alias", "Exact prefix")]
    ]
    for prefix, alias in (*path_prefixes.items(), *item_prefixes.items()):
        aliases.append(
            [paragraph(alias, styles["small"]), paragraph(prefix, styles["small"])]
        )
    if len(aliases) > 1:
        result.append(_table(aliases, [width * 0.12, width * 0.88]))
    result.append(paragraph("Complete source-item mapping", styles["subheading"]))
    rows = [
        [
            paragraph(text, styles["small"])
            for text in ("Source", "Displayed item", "RFC6901 path")
        ]
    ]
    for source_ref, groups in layout.rows:
        path_prefix = source_ref.path.rpartition("/")[0]
        path_text = (
            path_prefixes.get(path_prefix, path_prefix)
            + source_ref.path[len(path_prefix) :]
        )
        item_text = "\n".join(group.text() for group in groups)
        rows.append(
            [
                paragraph(source_names[source_ref.checksum], styles["small"]),
                paragraph(item_text, styles["small"]),
                paragraph(path_text, styles["small"]),
            ]
        )
    result.append(_table(rows, [width * 0.08, width * 0.60, width * 0.32]))
    return result
