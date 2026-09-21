"""Calculate differences between scenarios without rerunning the models."""

from cryoopt.analysis.diff_cells import (
    build_cell,
)
from cryoopt.analysis.diff_conditions import capacity_condition_diagnostics
from cryoopt.analysis.diff_diagnostics import (
    diff_diagnostic,
    ordered_diagnostics,
)
from cryoopt.analysis.diff_metrics import (
    CABLE_METRIC_REGISTRY,
    STAGE_METRIC_REGISTRY,
)
from cryoopt.analysis.diff_models import (
    ComparableScenario,
    DeltaStatus,
    DiffStatus,
    MetricDiff,
    MetricScope,
    ScenarioDeltas,
    ScenarioOutcome,
    SourceValueStatus,
    UnavailableScenario,
)
from cryoopt.analysis.diff_sources import outcome_is_eligible
from cryoopt.analysis.diff_validation import validate_diff_request
from cryoopt.contracts.diagnostics import Diagnostic


def compare_named_scenarios(
    outcomes: tuple[ScenarioOutcome, ...],
    *,
    baseline_scenario_id: str,
) -> ScenarioDeltas:
    """Compare immutable source outcomes without invoking a forward model."""
    ordered_outcomes = tuple(sorted(outcomes, key=lambda item: item.scenario_id))
    baseline, failures = validate_diff_request(ordered_outcomes, baseline_scenario_id)
    if failures:
        return ScenarioDeltas(
            baseline_scenario_id=baseline_scenario_id,
            outcomes=ordered_outcomes,
            metrics=(),
            status=DiffStatus.FAILED,
            diagnostics=ordered_diagnostics(failures),
        )
    assert baseline is not None

    diagnostics = list(_outcome_diagnostics(ordered_outcomes))
    diagnostics.extend(capacity_condition_diagnostics(baseline, ordered_outcomes))
    rows: list[MetricDiff] = []
    stage_ids = sorted(
        {
            stage.stage_id
            for outcome in ordered_outcomes
            if isinstance(outcome, ComparableScenario)
            for stage in outcome.stage_balances
        }
    )
    for stage_id in stage_ids:
        for stage_metric in STAGE_METRIC_REGISTRY:
            cells = []
            for outcome in ordered_outcomes:
                cell, issues = build_cell(outcome, baseline, stage_id, stage_metric)
                cells.append(cell)
                diagnostics.extend(issues)
            rows.append(
                MetricDiff(
                    stage_id=stage_id,
                    metric_id=stage_metric.metric_id,
                    unit=stage_metric.unit,
                    cells=tuple(cells),
                )
            )

    cable_ids = sorted(
        {
            cable.cable_id
            for outcome in ordered_outcomes
            if isinstance(outcome, ComparableScenario)
            for cable in outcome.cable_results
        }
    )
    for cable_id in cable_ids:
        for cable_metric in CABLE_METRIC_REGISTRY:
            cells = []
            for outcome in ordered_outcomes:
                cell, issues = build_cell(outcome, baseline, cable_id, cable_metric)
                cells.append(cell)
                diagnostics.extend(issues)
            rows.append(
                MetricDiff(
                    stage_id=None,
                    metric_id=cable_metric.metric_id,
                    unit=cable_metric.unit,
                    cells=tuple(cells),
                    scope=MetricScope.CABLE,
                    cable_id=cable_id,
                )
            )

    metrics = tuple(rows)
    status = (
        DiffStatus.INCOMPLETE
        if _is_incomplete(ordered_outcomes, metrics)
        else DiffStatus.COMPLETE
    )
    return ScenarioDeltas(
        baseline_scenario_id=baseline_scenario_id,
        outcomes=ordered_outcomes,
        metrics=metrics,
        status=status,
        diagnostics=ordered_diagnostics(diagnostics),
    )


def _outcome_diagnostics(
    outcomes: tuple[ScenarioOutcome, ...],
) -> tuple[Diagnostic, ...]:
    diagnostics = []
    for outcome in outcomes:
        if isinstance(outcome, UnavailableScenario):
            code = "COMPARISON_OUTCOME_INELIGIBLE"
            message = "This scenario has no value for the selected metric."
            reason = "outcome_unavailable"
        elif not outcome_is_eligible(outcome):
            code = "COMPARISON_OUTCOME_INELIGIBLE"
            message = "Only complete and applicable outcomes are eligible for deltas."
            reason = "status_ineligible"
        else:
            continue
        diagnostics.append(
            diff_diagnostic(
                code,
                message,
                f"/outcomes/{outcome.scenario_id}",
                object_id=outcome.scenario_id,
                context={"reason": reason},
            )
        )
    return tuple(diagnostics)


def _is_incomplete(
    outcomes: tuple[ScenarioOutcome, ...],
    metrics: tuple[MetricDiff, ...],
) -> bool:
    if any(not outcome_is_eligible(outcome) for outcome in outcomes):
        return True
    for row in metrics:
        for cell in row.cells:
            if cell.source_status is not SourceValueStatus.AVAILABLE:
                return True
            if cell.absolute_status is not DeltaStatus.AVAILABLE:
                return True
            if cell.relative_status not in (
                DeltaStatus.AVAILABLE,
                DeltaStatus.RELATIVE_UNDEFINED,
            ):
                return True
    return False
