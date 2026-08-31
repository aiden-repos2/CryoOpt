"""Self-contained offline Plotly pages with equivalent accessible data tables."""

from hashlib import sha256
from html import escape
from typing import Any, cast

from cryoopt.visualization.plotly_traces import plot_traces
from cryoopt.visualization.view_plot_data import cell_detail, row_cell, selected_metrics
from cryoopt.visualization.view_types import ViewSpec


def plotly_html(view: ViewSpec, *, metric_id: str | None = None) -> str:
    """Render locally without a CDN, project JavaScript, or hidden data reduction."""
    import plotly.io as pio  # type: ignore[import-untyped]

    traces = plot_traces(view, metric_id)
    status = " | ".join(f"{tag.name}: {tag.value}" for tag in view.statuses)
    layout: dict[str, Any] = {
        "title": {"text": escape(view.title)},
        "template": "plotly_white",
        "barmode": "group",
        "height": 540,
        "margin": {"b": 140, "t": 75},
        "legend": {"orientation": "h", "y": 1.12},
        "xaxis": {"type": "category", "automargin": True},
        "yaxis": {"type": "linear", "automargin": True},
        "meta": {
            "artifact_hash": view.source_checksum,
            "result_fingerprint": view.source_result_fingerprint,
            "view_id": view.view_id,
        },
    }
    if view.kind == "cooling_curve":
        temperature_label = next(
            column.label for column in view.columns if column.column_id == "temperature"
        )
        layout["xaxis"] = {"type": "linear", "title": temperature_label}
        layout["yaxis"] = {"type": "linear", "title": "Capacity (W)"}
    elif view.view_id == "optimization-pareto":
        axes = tuple(
            item.label
            for item in view.columns
            if item.column_id in {"objective_0", "objective_1"}
        )
        if len(axes) != 2:
            raise ValueError("Pareto view requires two plotted objectives")
        layout["xaxis"] = {"type": "linear", "title": axes[0]}
        layout["yaxis"] = {"type": "linear", "title": axes[1]}
    elif view.rows and (metrics := selected_metrics(view, metric_id)):
        unit = row_cell(view, view.rows[0], metrics[0]).display_unit
        layout["yaxis"]["title"] = f"Value ({unit})" if unit else "Value"
    if not traces:
        layout["annotations"] = [
            {"text": "See the complete source-mapped table below.", "showarrow": False}
        ]
    identity = sha256(
        f"{view.source_checksum}:{view.view_id}:{metric_id}".encode()
    ).hexdigest()[:24]
    chart = cast(
        str,
        pio.to_html(
            {"data": traces, "layout": layout},
            full_html=False,
            include_plotlyjs=True,
            div_id=f"cryoopt-{identity}",
            config={"responsive": True, "displaylogo": False},
        ),
    )
    notices = "".join(f"<li>{escape(notice)}</li>" for notice in view.notices)
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{escape(view.title)}</title><style>"
        "body{font:15px system-ui,sans-serif;margin:20px;color:#172334;background:#fff}"
        "table{border-collapse:collapse;width:100%}"
        "th,td{border:1px solid #aeb9c5;padding:8px;text-align:left}"
        "th{background:#e8eef5}caption{font-weight:bold;text-align:left;margin:14px 0}"
        ".table-scroll{overflow:auto}a:focus,td:focus{outline:3px solid #174ea6}"
        "</style></head><body>"
        f"<h1>{escape(view.title)}</h1><p>{escape(status)}</p>"
        "<p>Conceptual engineering estimates; inspect completeness and evidence.</p>"
        "<a href='#source-table'>Skip chart to accessible source data</a>"
        f"<ul>{notices}</ul>{chart}{_table(view)}"
        f"<p>Source file: <code>{escape(view.source_checksum)}</code></p>"
        "</body></html>"
    )


def _table(view: ViewSpec) -> str:
    header = "".join(
        f"<th scope='col'>{escape(column.label)}</th>" for column in view.columns
    )
    rows = []
    for row in view.rows:
        cells = "".join(
            f"<td tabindex='0' data-cell-id='{escape(cell.cell_id, quote=True)}' "
            f"title='{escape(cell_detail(cell), quote=True)}'>"
            f"{escape(cell.display_text)}</td>"
            for cell in row.cells
        )
        rows.append(f"<tr>{cells}</tr>")
    if not rows:
        rows.append(
            f"<tr><td colspan='{max(1, len(view.columns))}'>"
            "No records in this result.</td></tr>"
        )
    return (
        "<div class='table-scroll'><table id='source-table'>"
        "<caption>Complete source-mapped data; unavailable is not zero</caption>"
        f"<thead><tr>{header}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
    )


__all__ = ["plotly_html"]
