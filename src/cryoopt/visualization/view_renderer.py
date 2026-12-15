"""Matplotlib publication images over the same source cells as interactive views."""

import json
from collections.abc import Callable
from io import BytesIO
from textwrap import fill
from typing import Any, Literal, cast

import matplotlib as mpl
from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from cryoopt.version import RELEASE_NAME
from cryoopt.visualization.view_plot_data import (
    category_label,
    numeric_value,
    row_cell,
    selected_metrics,
)
from cryoopt.visualization.view_types import ViewSpec


def render_view_png(view: ViewSpec, *, metric_id: str | None = None) -> bytes:
    """Render a deterministic image without looking up or recalculating a run."""
    return _render_image(view, metric_id, "png")


def render_view_svg(view: ViewSpec, *, metric_id: str | None = None) -> bytes:
    """Render the same marks as PNG in a standalone vector document."""
    return _render_image(view, metric_id, "svg")


def _render_image(
    view: ViewSpec, metric_id: str | None, format: Literal["png", "svg"]
) -> bytes:
    with mpl.rc_context(
        cast(
            Any,
            {
                "font.family": "DejaVu Sans",
                "font.size": 9,
                "text.parse_math": False,
                "svg.hashsalt": "cryoopt-view-v1",
            },
        )
    ):
        figure = Figure(figsize=(10, 6), dpi=150)
        axes = figure.add_subplot()
        figure.subplots_adjust(left=0.13, right=0.97, top=0.73, bottom=0.32)
        figure.suptitle(fill(view.title, 90), fontsize=13, y=0.97)
        status = " | ".join(f"{tag.name}: {tag.value}" for tag in view.statuses)
        figure.text(0.02, 0.9, fill(status, 135), fontsize=8, va="top")
        if view.kind == "cooling_curve":
            if metric_id not in {None, "capacity"}:
                raise ValueError(f"unknown cooling metric: {metric_id}")
            _cooling(axes, view)
        elif view.kind == "heat_flow":
            if metric_id not in {None, "heat_current_w"}:
                raise ValueError(f"unknown heat-flow metric: {metric_id}")
            _flow(axes, view)
        else:
            _bars(axes, view, metric_id)
        notices = " ".join(view.notices)
        figure.text(0.02, 0.12, fill(notices, 140), fontsize=8, va="top")
        figure.text(
            0.02,
            0.025,
            f"{RELEASE_NAME} | Model estimate | Source: {view.source_checksum}",
            fontsize=7,
        )
        metadata = {
            "Title": view.title,
            "Software": RELEASE_NAME,
            "Description": json.dumps(
                {
                    "view_id": view.view_id,
                    "source_artifact_hash": view.source_checksum,
                    "result_fingerprint": view.source_result_fingerprint,
                    "cells": [
                        {
                            "id": cell.cell_id,
                            "path": cell.source.path,
                            "artifact_hash": cell.source.checksum,
                        }
                        for row in view.rows
                        for cell in row.cells
                    ],
                },
                sort_keys=True,
            ),
        }
        buffer = BytesIO()
        if format == "png":
            print_png = cast(Callable[..., None], FigureCanvasAgg(figure).print_png)
            print_png(buffer, metadata=metadata)
        else:
            figure.savefig(
                buffer,
                format="svg",
                metadata={
                    "Title": metadata["Title"],
                    "Description": metadata["Description"],
                    "Creator": RELEASE_NAME,
                    "Date": None,
                },
            )
        figure.clear()
        return buffer.getvalue()


def _bars(axes: Axes, view: ViewSpec, metric_id: str | None) -> None:
    metrics = selected_metrics(view, metric_id)
    if not metrics or not view.rows:
        _empty(axes, "No numeric chart data. See the complete accompanying table.")
        return
    positions = tuple(range(len(view.rows)))
    width = 0.8 / len(metrics)
    for index, metric in enumerate(metrics):
        cells = tuple(row_cell(view, row, metric) for row in view.rows)
        values = tuple(numeric_value(cell) for cell in cells)
        offset = (index - (len(metrics) - 1) / 2) * width
        x = tuple(position + offset for position in positions)
        label = next(
            column.label for column in view.columns if column.column_id == metric
        )
        unit = next((cell.display_unit for cell in cells if cell.display_unit), "")
        axes.bar(
            x,
            tuple(float("nan") if value is None else value for value in values),
            width=width,
            label=f"{label} ({unit})" if unit and f"({unit})" not in label else label,
            hatch=("/", "x", ".", "\\", "-", "+")[index % 6],
            edgecolor="#263548",
        )
        for position, value in zip(x, values, strict=True):
            if value is None or value == 0.0:
                axes.annotate(
                    "N/A" if value is None else "0",
                    (position, 0),
                    xytext=(0, 4),
                    textcoords="offset points",
                    ha="center",
                    fontsize=7,
                )
    _categories(axes, tuple(category_label(view, row) for row in view.rows))
    axes.axhline(0, color="#263548", linewidth=0.8)
    axes.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.0),
        ncols=min(3, len(metrics)),
        fontsize=8,
    )
    axes.grid(axis="y", linestyle=":", linewidth=0.6)


def _flow(axes: Axes, view: ViewSpec) -> None:
    if not view.rows:
        _empty(axes, "No heat contributions in this run.")
        return
    labels = tuple(
        f"{row_cell(view, row, 'source').display_text} → "
        f"{row_cell(view, row, 'target').display_text}"
        for row in view.rows
    )
    values = tuple(
        numeric_value(row_cell(view, row, "heat_current_w")) for row in view.rows
    )
    axes.bar(
        tuple(range(len(values))),
        tuple(float("nan") if value is None else value for value in values),
        color="#4477aa",
        hatch="/",
        edgecolor="#263548",
    )
    for index, value in enumerate(values):
        if value is None or value == 0.0:
            axes.annotate(
                "N/A" if value is None else "0",
                (index, 0),
                xytext=(0, 4),
                textcoords="offset points",
                ha="center",
                fontsize=7,
            )
    _categories(axes, labels)
    axes.set_ylabel("Directed contribution heat (W)")
    axes.grid(axis="y", linestyle=":", linewidth=0.6)


def _cooling(axes: Axes, view: ViewSpec) -> None:
    for role, label, marker in (
        ("knot-", "Authored knots", "o"),
        ("domain-", "Declared constant domain", "s"),
        ("operating", "Recorded operating point", "D"),
    ):
        rows = tuple(
            row for row in view.rows if row.row_id.rpartition(":")[2].startswith(role)
        )
        if not rows:
            continue
        x = tuple(numeric_value(row_cell(view, row, "temperature")) for row in rows)
        y = tuple(numeric_value(row_cell(view, row, "capacity")) for row in rows)
        axes.plot(
            tuple(float("nan") if value is None else value for value in x),
            tuple(float("nan") if value is None else value for value in y),
            marker=marker,
            linestyle="-" if role == "domain-" else "none",
            label=label,
        )
        if any(value is None for value in y):
            axes.annotate(
                f"{label}: unavailable",
                (0.01, 0.95),
                xycoords="axes fraction",
                va="top",
            )
    axes.set_xlabel(
        next(
            column.label for column in view.columns if column.column_id == "temperature"
        )
    )
    axes.set_ylabel("Capacity (W)")
    axes.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncols=2, fontsize=8)
    axes.grid(linestyle=":", linewidth=0.6)


def _categories(axes: Axes, labels: tuple[str, ...]) -> None:
    interval = max(1, (len(labels) + 11) // 12)
    indexes = tuple(range(0, len(labels), interval))
    axes.set_xticks(indexes, tuple(fill(labels[index], 30) for index in indexes))
    axes.tick_params(axis="x", labelrotation=30, labelsize=7)
    if interval > 1:
        axes.set_xlabel(
            "Every value is plotted; full labels and exact values "
            "are in the accompanying table"
        )


def _empty(axes: Axes, message: str) -> None:
    axes.set_axis_off()
    axes.text(
        0.5, 0.5, fill(message, 70), transform=axes.transAxes, ha="center", va="center"
    )


__all__ = ["render_view_png", "render_view_svg"]
