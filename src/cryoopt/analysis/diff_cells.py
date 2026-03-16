"""Calculate absolute and relative differences from the baseline."""

from math import fsum, isfinite

from cryoopt.analysis.diff_diagnostics import diff_diagnostic
from cryoopt.analysis.diff_metrics import MetricDefinition
from cryoopt.analysis.diff_models import (
    ComparableScenario,
    DeltaStatus,
    DiffCell,
    ScenarioOutcome,
    SourceValueStatus,
    UnavailableScenario,
)
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.status import ApplicabilityStatus, CalculationStatus


def source_value(
    outcome: ScenarioOutcome,
    stage_id: str,
    metric: MetricDefinition,
) -> tuple[float | None, SourceValueStatus]:
    if isinstance(outcome, UnavailableScenario):
        return None, SourceValueStatus.OUTCOME_UNAVAILABLE
    stage = next(
        (item for item in outcome.stage_balances if item.stage_id == stage_id),
        None,
    )
    if stage is None:
        return None, SourceValueStatus.STAGE_MISSING
    value = metric.extract(stage)
    if value is None:
        return None, SourceValueStatus.METRIC_UNAVAILABLE
    return value, SourceValueStatus.AVAILABLE


def outcome_is_eligible(outcome: ScenarioOutcome) -> bool:
    return (
        isinstance(outcome, ComparableScenario)
        and outcome.system_balance.calculation_status is CalculationStatus.COMPLETE
        and outcome.system_balance.applicability_status
        is ApplicabilityStatus.APPLICABLE
    )


def build_cell(
    outcome: ScenarioOutcome,
    baseline: ScenarioOutcome,
    stage_id: str,
    metric: MetricDefinition,
) -> tuple[DiffCell, tuple[Diagnostic, ...]]:
    value, source_status = source_value(outcome, stage_id, metric)
    baseline_value, baseline_source_status = source_value(baseline, stage_id, metric)
    path = f"/metrics/{stage_id}/{metric.metric_id}/{outcome.scenario_id}"
    codes: list[str] = []
    diagnostics: list[Diagnostic] = []

    if not outcome_is_eligible(baseline):
        absolute_status = relative_status = DeltaStatus.BASELINE_INELIGIBLE
        codes.append("COMPARISON_OUTCOME_INELIGIBLE")
    elif not outcome_is_eligible(outcome):
        absolute_status = relative_status = DeltaStatus.OUTCOME_INELIGIBLE
        codes.append("COMPARISON_OUTCOME_INELIGIBLE")
    elif source_status is not SourceValueStatus.AVAILABLE:
        absolute_status = relative_status = DeltaStatus.SOURCE_UNAVAILABLE
        codes.append("COMPARISON_METRIC_UNAVAILABLE")
        diagnostics.append(
            diff_diagnostic(
                codes[-1],
                "The scenario does not provide this source metric.",
                path,
                object_id=outcome.scenario_id,
                context={"reason": "source", "source_status": source_status},
            )
        )
    elif baseline_source_status is not SourceValueStatus.AVAILABLE:
        absolute_status = relative_status = DeltaStatus.BASELINE_UNAVAILABLE
        codes.append("COMPARISON_METRIC_UNAVAILABLE")
        diagnostics.append(
            diff_diagnostic(
                codes[-1],
                "The baseline does not provide this source metric.",
                path,
                object_id=outcome.scenario_id,
                context={
                    "reason": "baseline",
                    "source_status": baseline_source_status,
                },
            )
        )
    else:
        assert value is not None
        assert baseline_value is not None
        absolute, absolute_status, relative, relative_status = _calculate_deltas(
            value, baseline_value
        )
        if absolute_status is DeltaStatus.NUMERIC_INVALID:
            codes.append("COMPARISON_NUMERIC_INVALID")
            diagnostics.append(_numeric_diagnostic(path, outcome.scenario_id))
        elif relative_status is DeltaStatus.RELATIVE_UNDEFINED:
            codes.append("COMPARISON_RELATIVE_DELTA_UNDEFINED")
            diagnostics.append(
                diff_diagnostic(
                    codes[-1],
                    "Relative delta is undefined for an exact zero baseline.",
                    path,
                    object_id=outcome.scenario_id,
                )
            )
        elif relative_status is DeltaStatus.NUMERIC_INVALID:
            codes.append("COMPARISON_NUMERIC_INVALID")
            diagnostics.append(_numeric_diagnostic(path, outcome.scenario_id))
        return (
            DiffCell(
                scenario_id=outcome.scenario_id,
                source_value=value,
                source_status=source_status,
                absolute_delta=absolute,
                absolute_status=absolute_status,
                relative_delta=relative,
                relative_status=relative_status,
                diagnostic_codes=tuple(codes),
            ),
            tuple(diagnostics),
        )

    return (
        DiffCell(
            scenario_id=outcome.scenario_id,
            source_value=value,
            source_status=source_status,
            absolute_delta=None,
            absolute_status=absolute_status,
            relative_delta=None,
            relative_status=relative_status,
            diagnostic_codes=tuple(codes),
        ),
        tuple(diagnostics),
    )


def _calculate_deltas(
    value: float, baseline: float
) -> tuple[float | None, DeltaStatus, float | None, DeltaStatus]:
    try:
        absolute = fsum((value, -baseline))
    except OverflowError:
        return None, DeltaStatus.NUMERIC_INVALID, None, DeltaStatus.NUMERIC_INVALID
    if not isfinite(absolute):
        return None, DeltaStatus.NUMERIC_INVALID, None, DeltaStatus.NUMERIC_INVALID
    if baseline == 0.0:
        return (
            absolute,
            DeltaStatus.AVAILABLE,
            None,
            DeltaStatus.RELATIVE_UNDEFINED,
        )
    try:
        relative = absolute / abs(baseline)
    except OverflowError:
        return absolute, DeltaStatus.AVAILABLE, None, DeltaStatus.NUMERIC_INVALID
    if not isfinite(relative):
        return absolute, DeltaStatus.AVAILABLE, None, DeltaStatus.NUMERIC_INVALID
    return absolute, DeltaStatus.AVAILABLE, relative, DeltaStatus.AVAILABLE


def _numeric_diagnostic(path: str, scenario_id: str) -> Diagnostic:
    return diff_diagnostic(
        "COMPARISON_NUMERIC_INVALID",
        "The difference is not a finite number.",
        path,
        object_id=scenario_id,
    )
