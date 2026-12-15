"""Deterministic Matplotlib rendering for frozen figure specifications."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from typing import Any, Literal, cast

import matplotlib as mpl
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_svg import FigureCanvasSVG
from matplotlib.figure import Figure

from cryoopt.contracts.run import AnalysisRun
from cryoopt.version import RELEASE_NAME, __version__
from cryoopt.visualization.specifications import FigureSpec, run_figure_specs
from cryoopt.visualization.svg_clip_ids import normalize_svg_clip_ids

type FigureFormat = Literal["png", "svg"]

_MEDIA_TYPES = {"png": "image/png", "svg": "image/svg+xml"}
_RC_PARAMS = {
    "font.family": "DejaVu Sans",
    "font.size": 9.0,
    "axes.titlesize": 10.0,
    "axes.labelsize": 9.0,
    "legend.fontsize": 8.0,
    "svg.fonttype": "none",
    "svg.hashsalt": "cryoopt-v1",
}


@dataclass(frozen=True, slots=True)
class RenderedFigure:
    name: str
    data: bytes
    media_type: str


def render_run_figures(
    run: AnalysisRun,
    formats: tuple[FigureFormat, ...],
) -> tuple[RenderedFigure, ...]:
    """Render every v0.1 run figure in deterministic filename order."""
    if len(set(formats)) != len(formats):
        raise ValueError("figure formats must be unique")
    unsupported = set(formats) - set(_MEDIA_TYPES)
    if unsupported:
        raise ValueError(f"unsupported figure format: {min(unsupported)}")
    rendered = [
        _render(spec, output_format)
        for spec in run_figure_specs(run)
        for output_format in formats
    ]
    return tuple(sorted(rendered, key=lambda item: item.name))


def _render(spec: FigureSpec, output_format: FigureFormat) -> RenderedFigure:
    description = _metadata_description(spec)
    with mpl.rc_context(cast(Any, _RC_PARAMS)):
        figure = _build_figure(spec)
        buffer = BytesIO()
        if output_format == "png":
            canvas = FigureCanvasAgg(figure)
            print_png = cast(Callable[..., None], canvas.print_png)
            print_png(
                buffer,
                metadata={
                    "Software": RELEASE_NAME,
                    "Title": spec.title,
                    "Description": description,
                },
            )
        else:
            svg_canvas = FigureCanvasSVG(figure)
            print_svg = cast(Callable[..., None], svg_canvas.print_svg)
            print_svg(
                buffer,
                metadata={
                    "Creator": RELEASE_NAME,
                    "Date": "1970-01-01T00:00:00Z",
                    "Title": spec.title,
                    "Description": description,
                },
            )
        figure.clear()
    data = buffer.getvalue()
    if output_format == "svg":
        data = normalize_svg_clip_ids(data)
    return RenderedFigure(
        name=f"{spec.figure_id}.{output_format}",
        data=data,
        media_type=_MEDIA_TYPES[output_format],
    )


def _build_figure(spec: FigureSpec) -> Figure:
    width = min(16.0, max(8.0, 0.65 * len(spec.categories)))
    figure = Figure(figsize=(width, 5.4), dpi=120, layout="constrained")
    figure.set_layout_engine("constrained", rect=(0.0, 0.12, 1.0, 0.88))
    grid = figure.add_gridspec(2, 1, height_ratios=(0.08, 1.0))
    axes = figure.add_subplot(grid[1])
    header = figure.add_subplot(grid[0])
    header.set_axis_off()
    figure.suptitle(spec.title, fontsize=13, fontweight="bold")
    header.set_title(_status_line(spec), loc="left")
    _add_context_footer(figure, spec)
    if not spec.categories or _all_values_missing(spec):
        axes.set_axis_off()
        axes.text(
            0.5,
            0.5,
            spec.empty_message,
            ha="center",
            va="center",
            transform=axes.transAxes,
            bbox={"boxstyle": "round", "facecolor": "#F2F2F2"},
        )
        return figure

    positions = tuple(float(index) for index in range(len(spec.categories)))
    width = 0.78 / len(spec.series)
    for series_index, series in enumerate(spec.series):
        offset = (series_index - (len(spec.series) - 1) / 2.0) * width
        bar_positions = tuple(position + offset for position in positions)
        values = tuple(
            float("nan") if value is None else value for value in series.values
        )
        axes.bar(
            bar_positions,
            values,
            width=width,
            label=series.label,
            color=series.color,
            edgecolor="#222222",
            linewidth=0.8,
            hatch=series.hatch,
        )
        for position, value in zip(bar_positions, series.values, strict=True):
            if value is None:
                axes.annotate(
                    "N/A",
                    (position, 0.0),
                    xytext=(0, 4),
                    textcoords="offset points",
                    ha="center",
                    va="bottom",
                    rotation=90,
                    fontsize=7,
                )

    axes.axhline(0.0, color="#222222", linewidth=0.8)
    axes.set_xlabel(spec.x_label)
    axes.set_ylabel(spec.y_label)
    axes.set_xticks(positions, tuple(item.label for item in spec.categories))
    axes.tick_params(axis="x", labelrotation=25)
    for label in axes.get_xticklabels():
        label.set_horizontalalignment("right")
    axes.ticklabel_format(axis="y", style="sci", scilimits=(-3, 3), useMathText=True)
    axes.grid(axis="y", linestyle=":", linewidth=0.6, alpha=0.7)
    header.legend(
        *axes.get_legend_handles_labels(),
        frameon=False,
        loc="center",
        ncols=min(3, len(spec.series)),
    )
    flagged = _flagged_categories(spec)
    notes = []
    if flagged:
        notes.append(f"Flagged or unavailable: {', '.join(flagged)}")
    if spec.selection_note is not None:
        notes.append(spec.selection_note)
    if notes:
        figure.text(
            0.01,
            0.062,
            " | ".join(notes),
            fontsize=7,
        )
    return figure


def _all_values_missing(spec: FigureSpec) -> bool:
    return not any(
        value is not None for series in spec.series for value in series.values
    )


def _flagged_categories(spec: FigureSpec) -> tuple[str, ...]:
    return tuple(
        item.label
        for item in spec.categories
        if item.status not in {"complete", "valid"}
        or item.applicability_status != "applicable"
    )


def _status_line(spec: FigureSpec) -> str:
    context = spec.context
    return (
        f"Scenario {context.scenario_id} | calculation: "
        f"{context.calculation_status} | applicability: "
        f"{context.applicability_status}\nevidence: "
        f"{context.evidence_status} | feasibility: "
        f"{context.feasibility_status} | diagnostics: "
        f"{len(context.diagnostic_codes)}"
    )


def _add_context_footer(figure: Figure, spec: FigureSpec) -> None:
    context = spec.context
    result = context.result_fingerprint.removeprefix("sha256:")[:12]
    engine = (
        RELEASE_NAME
        if context.package_version == __version__
        else f"CryoOpt {context.package_version}"
    )
    figure.text(
        0.01,
        0.012,
        (
            f"Project {context.project_id} | Scenario {context.scenario_id} | "
            f"Run {context.run_id}\n{engine} | "
            f"Result {result}"
        ),
        fontsize=6,
        va="bottom",
    )


def _metadata_description(spec: FigureSpec) -> str:
    context = spec.context
    payload = {
        "artifact_hash": context.checksum,
        "catalog_records": list(context.catalog_records),
        "diagnostic_codes": list(context.diagnostic_codes),
        "figure_id": spec.figure_id,
        "model_versions": list(context.model_versions),
        "package_version": context.package_version,
        "project_fingerprint": context.project_fingerprint,
        "project_id": context.project_id,
        "result_fingerprint": context.result_fingerprint,
        "run_id": context.run_id,
        "scenario_fingerprint": context.scenario_fingerprint,
        "scenario_id": context.scenario_id,
        "source_artifact_hash": context.source_checksum,
        "status": {
            "applicability": context.applicability_status,
            "calculation": context.calculation_status,
            "evidence": context.evidence_status,
            "feasibility": context.feasibility_status,
        },
    }
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


__all__ = ["FigureFormat", "RenderedFigure", "render_run_figures"]
