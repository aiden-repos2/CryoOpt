from dataclasses import FrozenInstanceError

import pytest
from tests.unit.diff_support import heating_scenario, scenario

from cryoopt.analysis.diff_models import (
    DeltaStatus,
    DiffStatus,
    MetricDiff,
    MetricId,
    ScenarioDeltas,
)
from cryoopt.analysis.scenario_diff import compare_named_scenarios


def _row(result: ScenarioDeltas, stage_id: str, metric_id: MetricId) -> MetricDiff:
    return next(
        row
        for row in result.metrics
        if row.stage_id == stage_id and row.metric_id is metric_id
    )


def test_complete_diff_is_canonical_and_keeps_infeasible_results() -> None:
    baseline = scenario("baseline", load_w=4.0)
    candidate = scenario("candidate", load_w=12.0)
    original = (candidate, baseline)

    result = compare_named_scenarios(original, baseline_scenario_id="baseline")

    assert result.diff_version == 1
    assert result.status is DiffStatus.COMPLETE
    assert tuple(item.scenario_id for item in result.outcomes) == (
        "baseline",
        "candidate",
    )
    assert len(result.metrics) == 7
    assert tuple((row.stage_id, row.metric_id) for row in result.metrics) == tuple(
        sorted((row.stage_id, row.metric_id) for row in result.metrics)
    )
    margin_row = _row(result, "stage-a", MetricId.MARGIN)
    candidate_cell = margin_row.cells[1]
    assert candidate_cell.source_value == -2.0
    assert candidate_cell.absolute_delta == -8.0
    assert candidate_cell.relative_delta == pytest.approx(-8.0 / 6.0)
    assert original == (candidate, baseline)
    with pytest.raises(FrozenInstanceError):
        result.__setattr__("status", DiffStatus.FAILED)


@pytest.mark.parametrize("baseline_load", (0.0, -0.0), ids=("positive", "negative"))
def test_exact_zero_baseline_only_suppresses_relative_delta(
    baseline_load: float,
) -> None:
    result = compare_named_scenarios(
        (
            scenario("candidate", load_w=2.0),
            scenario("baseline", load_w=baseline_load),
        ),
        baseline_scenario_id="baseline",
    )

    row = _row(result, "stage-a", MetricId.SIGNED_BALANCE)
    candidate = row.cells[1]
    assert result.status is DiffStatus.COMPLETE
    assert candidate.absolute_delta == 2.0
    assert candidate.absolute_status is DeltaStatus.AVAILABLE
    assert candidate.relative_delta is None
    assert candidate.relative_status is DeltaStatus.RELATIVE_UNDEFINED
    assert "COMPARISON_RELATIVE_DELTA_UNDEFINED" in candidate.diagnostic_codes


def test_stage_union_emits_every_required_metric_and_missing_cells() -> None:
    result = compare_named_scenarios(
        (
            scenario("baseline", stage_id="stage-a"),
            scenario("candidate", stage_id="stage-b"),
        ),
        baseline_scenario_id="baseline",
    )

    assert result.status is DiffStatus.INCOMPLETE
    assert len(result.metrics) == 14
    row = _row(result, "stage-b", MetricId.CAPACITY)
    baseline_cell = row.cells[0]
    candidate_cell = row.cells[1]
    assert baseline_cell.source_value is None
    assert candidate_cell.source_value == 10.0
    assert candidate_cell.absolute_status is DeltaStatus.BASELINE_UNAVAILABLE


def test_relative_overflow_is_a_typed_numeric_failure() -> None:
    result = compare_named_scenarios(
        (
            scenario("baseline", load_w=0.0, capacity_w=5e-324),
            scenario("candidate", load_w=0.0, capacity_w=1e308),
        ),
        baseline_scenario_id="baseline",
    )

    row = _row(result, "stage-a", MetricId.CAPACITY)
    candidate = row.cells[1]
    assert result.status is DiffStatus.INCOMPLETE
    assert candidate.absolute_delta == 1e308
    assert candidate.relative_delta is None
    assert candidate.relative_status is DeltaStatus.NUMERIC_INVALID
    assert "COMPARISON_NUMERIC_INVALID" in candidate.diagnostic_codes


def test_negative_signed_baseline_uses_its_absolute_magnitude() -> None:
    result = compare_named_scenarios(
        (
            heating_scenario("baseline", heat_w=4.0),
            heating_scenario("candidate", heat_w=2.0),
        ),
        baseline_scenario_id="baseline",
    )

    candidate = _row(result, "stage-a", MetricId.SIGNED_BALANCE).cells[1]
    assert candidate.source_value == -2.0
    assert candidate.absolute_delta == 2.0
    assert candidate.relative_delta == 0.5


def test_absolute_subtraction_overflow_is_typed_and_never_clipped() -> None:
    result = compare_named_scenarios(
        (
            heating_scenario("baseline", heat_w=1e308, capacity_w=1e308),
            scenario("candidate", load_w=1e308, capacity_w=1e308),
        ),
        baseline_scenario_id="baseline",
    )

    candidate = _row(result, "stage-a", MetricId.SIGNED_BALANCE).cells[1]
    assert candidate.absolute_delta is None
    assert candidate.absolute_status is DeltaStatus.NUMERIC_INVALID
    assert candidate.relative_delta is None
    assert candidate.relative_status is DeltaStatus.NUMERIC_INVALID


def test_declaration_order_cannot_change_the_result() -> None:
    baseline = scenario("baseline", load_w=4.0)
    candidate = scenario("candidate", load_w=6.0)

    forward = compare_named_scenarios(
        (baseline, candidate), baseline_scenario_id="baseline"
    )
    reverse = compare_named_scenarios(
        (candidate, baseline), baseline_scenario_id="baseline"
    )

    assert forward == reverse
