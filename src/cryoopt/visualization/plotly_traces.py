"""Plotly trace dictionaries whose marks retain their exact source-cell IDs."""

from html import escape
from typing import Any

from cryoopt.visualization.view_plot_data import (
    category_label,
    cell_detail,
    numeric_value,
    row_cell,
    selected_metrics,
)
from cryoopt.visualization.view_types import ViewSpec


def plot_traces(view: ViewSpec, metric_id: str | None) -> list[dict[str, Any]]:
    if view.view_id == "optimization-pareto":
        if metric_id is not None:
            raise ValueError("Pareto view uses its first two declared objectives")
        return _pareto(view)
    if view.kind == "heat_flow":
        if metric_id not in {None, "heat_current_w"}:
            raise ValueError(f"unknown heat-flow metric: {metric_id}")
        return _flow(view)
    if view.kind == "cooling_curve":
        if metric_id not in {None, "capacity"}:
            raise ValueError(f"unknown cooling metric: {metric_id}")
        return _cooling(view)
    traces = []
    for index, metric in enumerate(selected_metrics(view, metric_id)):
        cells = tuple(row_cell(view, row, metric) for row in view.rows)
        label = next(
            column.label for column in view.columns if column.column_id == metric
        )
        traces.append(
            {
                "type": "bar",
                "name": escape(label),
                "x": [escape(category_label(view, row)) for row in view.rows],
                "y": [numeric_value(cell) for cell in cells],
                "ids": [cell.cell_id for cell in cells],
                "customdata": [escape(cell_detail(cell)) for cell in cells],
                "hovertemplate": "%{customdata}<extra></extra>",
                "marker": {
                    "pattern": {"shape": ("/", "x", ".", "\\", "-", "+")[index % 6]}
                },
            }
        )
    return traces


def _pareto(view: ViewSpec) -> list[dict[str, Any]]:
    if not view.rows:
        return []
    objective_columns = tuple(
        item.column_id
        for item in view.columns
        if item.column_id.startswith("objective_")
    )
    if len(objective_columns) not in (2, 3):
        raise ValueError("Pareto view requires two or three objective columns")
    x = tuple(row_cell(view, row, objective_columns[0]) for row in view.rows)
    y = tuple(row_cell(view, row, objective_columns[1]) for row in view.rows)
    third = (
        tuple(row_cell(view, row, objective_columns[2]) for row in view.rows)
        if len(objective_columns) == 3
        else None
    )
    details = []
    for index, row in enumerate(view.rows):
        parts = [row.row_id, cell_detail(x[index]), cell_detail(y[index])]
        if third is not None:
            parts.append(cell_detail(third[index]))
        details.append(escape(" | ".join(parts)))
    return [
        {
            "type": "scatter",
            "name": "Nondominated supplied designs",
            "mode": "markers",
            "x": [numeric_value(cell) for cell in x],
            "y": [numeric_value(cell) for cell in y],
            "ids": [cell.cell_id for cell in y],
            "customdata": details,
            "hovertemplate": "%{customdata}<extra></extra>",
            "marker": {"symbol": "circle", "size": 10},
            "connectgaps": False,
        }
    ]


def _flow(view: ViewSpec) -> list[dict[str, Any]]:
    nodes: list[str] = []
    sources: list[int] = []
    targets: list[int] = []
    values: list[float] = []
    details: list[str] = []
    for row in view.rows:
        source = str(row_cell(view, row, "source").display_value)
        target = str(row_cell(view, row, "target").display_value)
        for node in (source, target):
            if node not in nodes:
                nodes.append(node)
        cell = row_cell(view, row, "heat_current_w")
        value = numeric_value(cell)
        if value is None or value == 0.0:
            continue
        sources.append(nodes.index(source))
        targets.append(nodes.index(target))
        values.append(value)
        details.append(escape(f"{source} → {target} | {cell_detail(cell)}"))
    return [
        {
            "type": "sankey",
            "arrangement": "snap",
            "orientation": "h",
            "node": {
                "label": [escape(node) for node in nodes],
                "pad": 20,
                "thickness": 18,
            },
            "link": {
                "source": sources,
                "target": targets,
                "value": values,
                "customdata": details,
                "hovertemplate": "%{customdata}<extra></extra>",
            },
        }
    ]


def _cooling(view: ViewSpec) -> list[dict[str, Any]]:
    groups = (
        ("Authored knots", "knot-", "markers", "circle"),
        ("Declared constant domain", "domain-", "lines+markers", "square"),
        ("Recorded operating point", "operating", "markers", "diamond"),
    )
    traces = []
    for label, role, mode, symbol in groups:
        rows = tuple(
            row for row in view.rows if row.row_id.rpartition(":")[2].startswith(role)
        )
        if not rows:
            continue
        x = tuple(row_cell(view, row, "temperature") for row in rows)
        y = tuple(row_cell(view, row, "capacity") for row in rows)
        traces.append(
            {
                "type": "scatter",
                "name": label,
                "mode": mode,
                "x": [numeric_value(cell) for cell in x],
                "y": [numeric_value(cell) for cell in y],
                "ids": [cell.cell_id for cell in y],
                "customdata": [
                    escape(f"{cell_detail(a)} | {cell_detail(b)}")
                    for a, b in zip(x, y, strict=True)
                ],
                "hovertemplate": "%{customdata}<extra></extra>",
                "marker": {"symbol": symbol, "size": 10},
                "connectgaps": False,
            }
        )
    return traces
