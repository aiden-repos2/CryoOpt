"""Small table projection with exact pointers, including explicit null ancestors."""

from dataclasses import replace

from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.run import AnalysisRun
from cryoopt.visualization.view_cells import ViewSource, pointer_value, source_cell
from cryoopt.visualization.view_types import TableColumn, ViewRow, ViewSpec

type SummaryField = tuple[str, str, str | None]


def _source_path(source: ViewSource, path: str) -> str:
    parts = path.split("/")[1:]
    for index in range(1, len(parts)):
        ancestor = "/" + "/".join(parts[:index])
        if pointer_value(source.payload, ancestor) is None:
            return ancestor
    return path


def summary_table(
    document: AnalysisRun | ScenarioDiff,
    source: ViewSource,
    name: str,
    title: str,
    fields: tuple[SummaryField, ...],
    bases: tuple[str, ...],
    *,
    row_fields: tuple[tuple[SummaryField, ...], ...] | None = None,
    currencies: tuple[str | None, ...] = (),
    notices: tuple[str, ...] = (),
) -> ViewSpec:
    rows = []
    for index, base in enumerate(bases):
        selected = fields if row_fields is None else row_fields[index]
        currency = currencies[index] if currencies else None
        identity = f"summary:{name}:{index}"
        cells = []
        for field_index, (key, _, unit) in enumerate(selected):
            cell = source_cell(
                source,
                f"{identity}:{field_index}",
                _source_path(source, base + "/" + key),
                unit=currency if unit == "money" else unit,
            )
            if key.endswith(("status", "capacity_basis", "outcome_type", "/state")):
                cell = replace(cell, display_text=cell.display_text.replace("_", " "))
            cells.append(cell)
        rows.append(ViewRow(identity, tuple(cells)))
    return ViewSpec(
        "summary-" + name,
        "table",
        title,
        document.checksum,
        document.result_fingerprint
        if isinstance(document, AnalysisRun)
        else document.diff_fingerprint,
        tuple(TableColumn(key, label) for key, label, _ in fields),
        tuple(rows),
        notices=notices,
    )
