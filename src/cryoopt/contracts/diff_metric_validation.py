"""Validate the complete set of stage and cable metrics."""

from cryoopt.contracts.diff import (
    CableMetricId,
    DeltaStatus,
    DiffMetricRow,
    DiffStatus,
    MetricScope,
    RunOutcomeReference,
    ScenarioDiff,
    SourceValueStatus,
    StageMetricId,
)
from cryoopt.contracts.diff_cell_validation import (
    outcome_eligible,
    validate_metric_cell,
)

_METRIC_UNITS = {
    StageMetricId.SIGNED_BALANCE: "W",
    StageMetricId.COOLING_REQUIRED: "W",
    StageMetricId.CAPACITY_REQUIRED: "W",
    StageMetricId.CAPACITY: "W",
    StageMetricId.MARGIN: "W",
    StageMetricId.UTILIZATION: "1",
    StageMetricId.RESERVE_FRACTION: "1",
    CableMetricId.MASS: "kg",
    CableMetricId.DELAY: "s",
    CableMetricId.ATTENUATION: "dB",
    CableMetricId.INPUT_POWER: "W",
    CableMetricId.OUTPUT_POWER: "W",
    CableMetricId.LOST_POWER: "W",
}


def validate_metric_rows(diff: ScenarioDiff) -> None:
    if not diff.metrics and any(
        isinstance(item, RunOutcomeReference) for item in diff.scenario_outcomes
    ):
        raise ValueError("run outcomes require scenario metric rows")
    row_keys = tuple(_row_key(row) for row in diff.metrics)
    if row_keys != tuple(sorted(set(row_keys))):
        raise ValueError("scenario metric rows must be unique and ordered")
    if row_keys != _expected_row_keys(diff):
        raise ValueError("every selected scenario must contain its metric registry")

    outcomes = {item.scenario_id: item for item in diff.scenario_outcomes}
    expected_cells = tuple(outcomes)
    baseline = outcomes[diff.baseline_scenario_id]
    for row in diff.metrics:
        if row.unit != _METRIC_UNITS[row.metric_id]:
            raise ValueError("scenario metric unit must match the metric registry")
        if tuple(cell.scenario_id for cell in row.cells) != expected_cells:
            raise ValueError("metric cells must match the ordered scenario outcomes")
        cells = {cell.scenario_id: cell for cell in row.cells}
        baseline_cell = cells[diff.baseline_scenario_id]
        for cell in row.cells:
            outcome = outcomes[cell.scenario_id]
            validate_metric_cell(
                outcome=outcome,
                baseline=baseline,
                row=row,
                cell=cell,
                baseline_cell=baseline_cell,
            )


def derive_diff_status(
    diff: ScenarioDiff,
) -> DiffStatus:
    outcomes_complete = all(outcome_eligible(item) for item in diff.scenario_outcomes)
    metrics_complete = all(
        cell.source_status is SourceValueStatus.AVAILABLE
        and cell.absolute_status is DeltaStatus.AVAILABLE
        and cell.relative_status
        in (DeltaStatus.AVAILABLE, DeltaStatus.RELATIVE_UNDEFINED)
        for row in diff.metrics
        for cell in row.cells
    )
    if outcomes_complete and metrics_complete:
        return DiffStatus.COMPLETE
    return DiffStatus.INCOMPLETE


def _row_key(row: DiffMetricRow) -> tuple[int, str, str]:
    if row.scope is MetricScope.STAGE:
        assert row.stage_id is not None
        return 0, row.stage_id, row.metric_id.value
    assert row.cable_id is not None
    return 1, row.cable_id, row.metric_id.value


def _expected_row_keys(
    diff: ScenarioDiff,
) -> tuple[tuple[int, str, str], ...]:
    stages = sorted(
        {
            stage_id
            for outcome in diff.scenario_outcomes
            if isinstance(outcome, RunOutcomeReference)
            for stage_id in outcome.stage_ids
        }
    )
    cables = sorted(
        {
            cable.cable_id
            for outcome in diff.scenario_outcomes
            if isinstance(outcome, RunOutcomeReference)
            for cable in outcome.cable_statuses
        }
    )
    stage_keys = (
        (0, target, metric.value)
        for target in stages
        for metric in sorted(StageMetricId, key=lambda item: item.value)
    )
    cable_keys = (
        (1, target, metric.value)
        for target in cables
        for metric in sorted(CableMetricId, key=lambda item: item.value)
    )
    return (*stage_keys, *cable_keys)
