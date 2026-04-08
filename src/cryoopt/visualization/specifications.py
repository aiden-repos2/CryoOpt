"""Renderer-neutral figure specifications projected from analysis runs."""

from dataclasses import dataclass
from typing import Literal

from cryoopt.contracts.contributions import Contribution
from cryoopt.contracts.run import AnalysisRun

type FigureId = Literal["heat_budget", "stage_margins", "contributions"]


@dataclass(frozen=True, slots=True)
class FigureContext:
    project_id: str
    scenario_id: str
    run_id: str
    source_checksum: str
    project_fingerprint: str
    scenario_fingerprint: str
    result_fingerprint: str
    checksum: str
    package_version: str
    model_versions: tuple[str, ...]
    catalog_records: tuple[str, ...]
    calculation_status: str
    applicability_status: str
    evidence_status: str
    feasibility_status: str
    diagnostic_codes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CategorySpec:
    category_id: str
    label: str
    status: str
    applicability_status: str
    diagnostic_codes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SeriesSpec:
    series_id: str
    label: str
    unit: str
    values: tuple[float | None, ...]
    color: str
    hatch: str


@dataclass(frozen=True, slots=True)
class FigureSpec:
    figure_id: FigureId
    title: str
    x_label: str
    y_label: str
    categories: tuple[CategorySpec, ...]
    series: tuple[SeriesSpec, ...]
    context: FigureContext
    empty_message: str
    selection_note: str | None = None


def run_figure_specs(run: AnalysisRun) -> tuple[FigureSpec, ...]:
    """Project persisted fields without recalculating scientific values."""
    context = _context(run)
    stages = tuple(
        CategorySpec(
            category_id=item.stage_id,
            label=item.stage_id,
            status=item.calculation_status.value,
            applicability_status=item.applicability_status.value,
            diagnostic_codes=item.diagnostic_codes,
        )
        for item in run.stage_balances
    )
    return (
        FigureSpec(
            figure_id="heat_budget",
            title="Stage heat budget",
            x_label="Temperature stage",
            y_label="Heat flow (W)",
            categories=stages,
            series=(
                _series(
                    "gross_heat_in",
                    "Gross heat in",
                    tuple(item.gross_heat_in_w for item in run.stage_balances),
                    "#4477AA",
                    "///",
                ),
                _series(
                    "gross_heat_out",
                    "Gross heat out",
                    tuple(item.gross_heat_out_w for item in run.stage_balances),
                    "#EE6677",
                    "\\\\",
                ),
                _series(
                    "cooling_required",
                    "Cooling required",
                    tuple(item.cooling_required_w for item in run.stage_balances),
                    "#228833",
                    "xx",
                ),
            ),
            context=context,
            empty_message="No available stage heat-budget values",
        ),
        FigureSpec(
            figure_id="stage_margins",
            title="Stage cooling margins",
            x_label="Temperature stage",
            y_label="Power / margin (W)",
            categories=stages,
            series=(
                _series(
                    "capacity_required",
                    "Capacity required",
                    tuple(item.capacity_required_w for item in run.stage_balances),
                    "#CCBB44",
                    "///",
                ),
                _series(
                    "capacity",
                    "Available capacity",
                    tuple(item.capacity_w for item in run.stage_balances),
                    "#66CCEE",
                    "\\\\",
                ),
                _series(
                    "margin",
                    "Margin",
                    tuple(item.margin_w for item in run.stage_balances),
                    "#AA3377",
                    "xx",
                ),
            ),
            context=context,
            empty_message="No available stage capacity or margin values",
        ),
        _contribution_spec(run, context),
    )


def _context(run: AnalysisRun) -> FigureContext:
    return FigureContext(
        project_id=run.input.project_id,
        scenario_id=run.input.scenario_id,
        run_id=run.run_id,
        source_checksum=run.input.source_checksum,
        project_fingerprint=run.input.project_fingerprint,
        scenario_fingerprint=run.input.input_fingerprint,
        result_fingerprint=run.result_fingerprint,
        checksum=run.checksum,
        package_version=run.engine.package_version,
        model_versions=tuple(
            f"{item.model_id}@{item.model_version}" for item in run.evidence_snapshot
        ),
        catalog_records=tuple(
            (
                f"{item.catalog_id}@{item.catalog_version}/"
                f"{item.record_id}@{item.record_version}:"
                f"{item.manifest_hash}:{item.record_hash}"
            )
            for item in run.catalog_snapshot
        ),
        calculation_status=run.status.calculation_status.value,
        applicability_status=run.status.applicability_status.value,
        evidence_status=run.status.evidence_status.value,
        feasibility_status=run.status.feasibility_status.value,
        diagnostic_codes=tuple(item.code for item in run.diagnostics),
    )


def _contribution_spec(run: AnalysisRun, context: FigureContext) -> FigureSpec:
    contributions, selection_note = _visible_contributions(run.contributions)
    return FigureSpec(
        figure_id="contributions",
        title="Thermal contributions",
        x_label="Contribution",
        y_label="Heat-current magnitude (W)",
        categories=tuple(_contribution_category(item) for item in contributions),
        series=(
            _series(
                "heat_current",
                "Heat-current magnitude",
                tuple(item.heat_current_w for item in contributions),
                "#4477AA",
                "///",
            ),
        ),
        context=context,
        empty_message="No contribution records are available",
        selection_note=selection_note,
    )


def _visible_contributions(
    contributions: tuple[Contribution, ...],
) -> tuple[tuple[Contribution, ...], str | None]:
    limit = 24
    if len(contributions) <= limit:
        return contributions, None
    ranked = sorted(
        contributions,
        key=lambda item: (-abs(item.heat_current_w or 0.0), item.contribution_id),
    )[:limit]
    visible = tuple(sorted(ranked, key=lambda item: item.contribution_id))
    note = f"Showing {limit} of {len(contributions)} contributions by magnitude"
    return visible, note


def _contribution_category(item: Contribution) -> CategorySpec:
    return CategorySpec(
        category_id=item.contribution_id,
        label=item.contribution_id,
        status=item.status.value,
        applicability_status=item.applicability_status.value,
        diagnostic_codes=item.diagnostic_codes,
    )


def _series(
    series_id: str,
    label: str,
    values: tuple[float | None, ...],
    color: str,
    hatch: str,
) -> SeriesSpec:
    return SeriesSpec(series_id, label, "W", values, color, hatch)


__all__ = [
    "CategorySpec",
    "FigureContext",
    "FigureSpec",
    "SeriesSpec",
    "run_figure_specs",
]
