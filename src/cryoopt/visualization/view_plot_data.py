"""Select source cells for plotting without computing scientific quantities."""

from cryoopt.visualization.view_types import DisplayCell, ViewRow, ViewSpec

_DEFAULT_METRICS = {
    "stage_budget": (
        "gross_heat_in_w",
        "gross_heat_out_w",
        "cooling_required_w",
        "capacity_required_w",
        "capacity_w",
        "margin_w",
    ),
    "cable_contributions": ("signed_heat_w",),
    "cable_trade": ("mass_kg",),
    "scenario_comparison": ("source_value",),
}


def row_cell(view: ViewSpec, row: ViewRow, column_id: str) -> DisplayCell:
    for index, column in enumerate(view.columns):
        if column.column_id == column_id:
            return row.cells[index]
    raise ValueError(f"unknown view metric: {column_id}")


def numeric_value(cell: DisplayCell) -> float | None:
    value = cell.display_value
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"cell is not numeric: {cell.cell_id}")
    return float(value)


def available_metrics(view: ViewSpec) -> tuple[str, ...]:
    if view.kind == "cooling_curve":
        return ("capacity",)
    if view.kind == "heat_flow":
        return ("heat_current_w",)
    return tuple(
        column.column_id
        for index, column in enumerate(view.columns)
        if any(
            row.cells[index].display_unit is not None
            or (
                isinstance(row.cells[index].display_value, (int, float))
                and not isinstance(row.cells[index].display_value, bool)
            )
            for row in view.rows
        )
    )


def selected_metrics(view: ViewSpec, metric_id: str | None) -> tuple[str, ...]:
    if metric_id is not None:
        if metric_id not in available_metrics(view):
            raise ValueError(f"unknown or nonnumeric metric: {metric_id}")
        return (metric_id,)
    columns = {column.column_id for column in view.columns}
    return tuple(
        name for name in _DEFAULT_METRICS.get(view.kind, ()) if name in columns
    )


def cell_detail(cell: DisplayCell) -> str:
    status = "; ".join(f"{tag.name}: {tag.value}" for tag in cell.statuses)
    diagnostics = ", ".join(cell.diagnostic_codes)
    return " | ".join(
        part
        for part in (
            cell.display_text,
            status,
            diagnostics,
            cell.cell_id,
            cell.source.path,
            cell.source.checksum,
        )
        if part
    )


def category_label(view: ViewSpec, row: ViewRow) -> str:
    if view.kind == "cable_contributions":
        return (
            f"{row_cell(view, row, 'contribution').display_text} @ "
            f"{row_cell(view, row, 'node_id').display_text}"
        )
    return row.cells[0].display_text


__all__ = [
    "available_metrics",
    "category_label",
    "cell_detail",
    "numeric_value",
    "row_cell",
    "selected_metrics",
]
