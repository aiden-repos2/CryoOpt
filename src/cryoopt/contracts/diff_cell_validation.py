"""Check that each saved delta agrees with the source values and status."""

from math import fsum, isfinite

from cryoopt.contracts.diff import (
    DeltaStatus,
    DiffMetricCell,
    DiffMetricRow,
    DiffOutcomeReference,
    MetricScope,
    ReportOutcomeReference,
    RunOutcomeReference,
    SourceValueStatus,
)
from cryoopt.contracts.status import ApplicabilityStatus, CalculationStatus

type _DeltaValues = tuple[float | None, DeltaStatus, float | None, DeltaStatus]


def validate_metric_cell(
    *,
    outcome: DiffOutcomeReference,
    baseline: DiffOutcomeReference,
    row: DiffMetricRow,
    cell: DiffMetricCell,
    baseline_cell: DiffMetricCell,
) -> None:
    _validate_source_status(outcome, row, cell)
    expected = _expected_delta(outcome, baseline, row, cell, baseline_cell)
    actual = (
        cell.absolute_delta,
        cell.absolute_status,
        cell.relative_delta,
        cell.relative_status,
    )
    if actual != expected:
        raise ValueError("metric cell deltas must match source values")
    if cell.diagnostic_codes != _expected_codes(expected):
        raise ValueError("cell diagnostic codes must match delta status")


def outcome_eligible(outcome: DiffOutcomeReference) -> bool:
    return isinstance(outcome, RunOutcomeReference) and _status_eligible(
        outcome.status.calculation_status, outcome.status.applicability_status
    )


def _validate_source_status(
    outcome: DiffOutcomeReference,
    row: DiffMetricRow,
    cell: DiffMetricCell,
) -> None:
    if isinstance(outcome, ReportOutcomeReference):
        allowed = {SourceValueStatus.OUTCOME_UNAVAILABLE}
    elif row.scope is MetricScope.STAGE:
        allowed = _stage_source_statuses(outcome, row)
    else:
        allowed = _cable_source_statuses(outcome, row)
    if cell.source_status not in allowed:
        raise ValueError("source status must match its outcome and metric scope")


def _stage_source_statuses(
    outcome: RunOutcomeReference, row: DiffMetricRow
) -> set[SourceValueStatus]:
    if row.stage_id not in outcome.stage_ids:
        return {SourceValueStatus.STAGE_MISSING}
    return {SourceValueStatus.AVAILABLE, SourceValueStatus.METRIC_UNAVAILABLE}


def _cable_source_statuses(
    outcome: RunOutcomeReference, row: DiffMetricRow
) -> set[SourceValueStatus]:
    cable = next(
        (item for item in outcome.cable_statuses if item.cable_id == row.cable_id),
        None,
    )
    if cable is None:
        return {SourceValueStatus.CABLE_MISSING}
    if not _status_eligible(cable.calculation_status, cable.applicability_status):
        return {SourceValueStatus.CABLE_UNAVAILABLE}
    return {SourceValueStatus.AVAILABLE, SourceValueStatus.METRIC_UNAVAILABLE}


def _expected_delta(
    outcome: DiffOutcomeReference,
    baseline: DiffOutcomeReference,
    row: DiffMetricRow,
    cell: DiffMetricCell,
    baseline_cell: DiffMetricCell,
) -> _DeltaValues:
    if not _target_eligible(baseline, row):
        return _unavailable(DeltaStatus.BASELINE_INELIGIBLE)
    if not _target_eligible(outcome, row):
        return _unavailable(DeltaStatus.OUTCOME_INELIGIBLE)
    if cell.source_status is not SourceValueStatus.AVAILABLE:
        return _unavailable(DeltaStatus.SOURCE_UNAVAILABLE)
    if baseline_cell.source_status is not SourceValueStatus.AVAILABLE:
        return _unavailable(DeltaStatus.BASELINE_UNAVAILABLE)
    assert cell.source_value is not None
    assert baseline_cell.source_value is not None
    return _calculate_delta(cell.source_value, baseline_cell.source_value)


def _target_eligible(outcome: DiffOutcomeReference, row: DiffMetricRow) -> bool:
    if not isinstance(outcome, RunOutcomeReference) or not outcome_eligible(outcome):
        return False
    if row.scope is MetricScope.STAGE:
        return True
    cable = next(
        (item for item in outcome.cable_statuses if item.cable_id == row.cable_id),
        None,
    )
    return cable is None or _status_eligible(
        cable.calculation_status, cable.applicability_status
    )


def _status_eligible(
    calculation: CalculationStatus, applicability: ApplicabilityStatus
) -> bool:
    return (
        calculation is CalculationStatus.COMPLETE
        and applicability is ApplicabilityStatus.APPLICABLE
    )


def _unavailable(status: DeltaStatus) -> _DeltaValues:
    return None, status, None, status


def _calculate_delta(value: float, baseline: float) -> _DeltaValues:
    try:
        absolute = fsum((value, -baseline))
    except OverflowError:
        return _unavailable(DeltaStatus.NUMERIC_INVALID)
    if not isfinite(absolute):
        return _unavailable(DeltaStatus.NUMERIC_INVALID)
    if baseline == 0.0:
        return absolute, DeltaStatus.AVAILABLE, None, DeltaStatus.RELATIVE_UNDEFINED
    try:
        relative = absolute / abs(baseline)
    except OverflowError:
        relative = float("inf")
    if not isfinite(relative):
        return absolute, DeltaStatus.AVAILABLE, None, DeltaStatus.NUMERIC_INVALID
    return absolute, DeltaStatus.AVAILABLE, relative, DeltaStatus.AVAILABLE


def _expected_codes(delta: _DeltaValues) -> tuple[str, ...]:
    statuses = {delta[1], delta[3]}
    if statuses & {DeltaStatus.OUTCOME_INELIGIBLE, DeltaStatus.BASELINE_INELIGIBLE}:
        return ("COMPARISON_OUTCOME_INELIGIBLE",)
    if statuses & {DeltaStatus.SOURCE_UNAVAILABLE, DeltaStatus.BASELINE_UNAVAILABLE}:
        return ("COMPARISON_METRIC_UNAVAILABLE",)
    if DeltaStatus.NUMERIC_INVALID in statuses:
        return ("COMPARISON_NUMERIC_INVALID",)
    if DeltaStatus.RELATIVE_UNDEFINED in statuses:
        return ("COMPARISON_RELATIVE_DELTA_UNDEFINED",)
    return ()
