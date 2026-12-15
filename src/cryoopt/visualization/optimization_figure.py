"""Publication-ready static projection of saved two-axis Pareto values."""

import json
from collections.abc import Callable
from io import BytesIO
from typing import Any, cast

import matplotlib as mpl
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_svg import FigureCanvasSVG
from matplotlib.figure import Figure

from cryoopt.version import RELEASE_NAME
from cryoopt.visualization.matplotlib_renderer import FigureFormat, RenderedFigure
from cryoopt.visualization.svg_clip_ids import normalize_svg_clip_ids
from cryoopt.visualization.view_plot_data import numeric_value, row_cell
from cryoopt.visualization.view_types import ViewSpec

_MEDIA_TYPES = {"png": "image/png", "svg": "image/svg+xml"}
_RC_PARAMS = {
    "font.family": "DejaVu Sans",
    "font.size": 9.0,
    "axes.titlesize": 10.0,
    "axes.labelsize": 9.0,
    "svg.fonttype": "none",
    "svg.hashsalt": "cryoopt-optimization-v1",
}


def render_pareto_figure(view: ViewSpec, output_format: FigureFormat) -> RenderedFigure:
    """Draw the first two exact objectives; the table retains any third."""
    if view.view_id != "optimization-pareto":
        raise ValueError("static Pareto rendering requires a Pareto view")
    if output_format not in _MEDIA_TYPES:
        raise ValueError(f"unsupported figure format: {output_format}")
    objectives = tuple(
        column for column in view.columns if column.column_id.startswith("objective_")
    )
    if len(objectives) not in (2, 3):
        raise ValueError("Pareto view requires two or three objectives")
    selection_withheld = any(
        status.name == "completion_status"
        and status.value == "complete_unverified"
        and status.source.checksum == view.source_checksum
        and status.source.path == "/completion_status"
        for status in view.statuses
    )
    title = (
        "Selection withheld: unverified choices" if selection_withheld else view.title
    )
    description = json.dumps(
        {
            "artifact_hash": view.source_checksum,
            "result_fingerprint": view.source_result_fingerprint,
            "view_id": view.view_id,
            "x_source_column": objectives[0].column_id,
            "y_source_column": objectives[1].column_id,
            "third_objective_in_frontier": len(objectives) == 3,
            "selection_withheld": selection_withheld,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    with mpl.rc_context(cast(Any, _RC_PARAMS)):
        figure = _figure(
            view, objectives[0].label, objectives[1].label, selection_withheld
        )
        buffer = BytesIO()
        if output_format == "png":
            canvas = FigureCanvasAgg(figure)
            cast(Callable[..., None], canvas.print_png)(
                buffer,
                metadata={
                    "Software": RELEASE_NAME,
                    "Title": title,
                    "Description": description,
                },
            )
        else:
            canvas_svg = FigureCanvasSVG(figure)
            cast(Callable[..., None], canvas_svg.print_svg)(
                buffer,
                metadata={
                    "Creator": RELEASE_NAME,
                    "Date": "1970-01-01T00:00:00Z",
                    "Title": title,
                    "Description": description,
                },
            )
        figure.clear()
    data = buffer.getvalue()
    if output_format == "svg":
        data = normalize_svg_clip_ids(data)
    return RenderedFigure(
        name=f"optimization_pareto.{output_format}",
        data=data,
        media_type=_MEDIA_TYPES[output_format],
    )


def _figure(
    view: ViewSpec, x_label: str, y_label: str, selection_withheld: bool
) -> Figure:
    figure = Figure(figsize=(7.2, 5.4), dpi=120, layout="constrained")
    axes = figure.add_subplot()
    axes.set_title(
        "Selection withheld: unverified choices" if selection_withheld else view.title
    )
    axes.set_xlabel(x_label)
    axes.set_ylabel(y_label)
    if selection_withheld or not view.rows:
        axes.text(
            0.5,
            0.5,
            (
                "Selection withheld: unverified choices"
                if selection_withheld
                else "No feasible nondominated design"
            ),
            ha="center",
            va="center",
            transform=axes.transAxes,
        )
    else:
        x = tuple(
            numeric_value(row_cell(view, row, "objective_0")) for row in view.rows
        )
        y = tuple(
            numeric_value(row_cell(view, row, "objective_1")) for row in view.rows
        )
        if any(value is None for value in (*x, *y)):
            raise ValueError("Pareto points must have both plotted objective values")
        axes.scatter(
            tuple(cast(float, value) for value in x),
            tuple(cast(float, value) for value in y),
            s=50,
            c="#126a8a",
            edgecolors="#172334",
            linewidths=0.6,
        )
        if len(view.rows) <= 20:
            for row, x_value, y_value in zip(view.rows, x, y, strict=True):
                axes.annotate(
                    row.row_id,
                    (x_value, y_value),
                    xytext=(5, 5),
                    textcoords="offset points",
                    fontsize=7,
                )
    axes.grid(linestyle=":", linewidth=0.6, alpha=0.7)
    figure.text(0.98, 0.01, RELEASE_NAME, ha="right", fontsize=7)
    if selection_withheld:
        figure.text(0.02, 0.01, "No Pareto front is asserted.", fontsize=7)
    elif any(column.column_id == "objective_2" for column in view.columns):
        figure.text(
            0.02,
            0.01,
            "Two-axis projection; frontier membership also uses objective 3.",
            fontsize=7,
        )
    else:
        figure.text(0.02, 0.01, "Best among evaluated, supplied choices.", fontsize=7)
    return figure


__all__ = ["render_pareto_figure"]
