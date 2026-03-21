from copy import deepcopy
from typing import cast

import pytest
from tests.golden.gld_010_support import (
    PAIR_DELTAS,
    RATIO_METRICS,
    close,
    compare_scenarios,
    evaluate_results,
)

from cryoopt.analysis import (
    ComparableScenario,
    DeltaStatus,
    DiffCell,
    DiffStatus,
    MetricId,
    ScenarioDeltas,
    SourceValueStatus,
)
from cryoopt.contracts.capacity import CapacityBasis


@pytest.mark.parametrize(
    ("scenario_ids", "capacity_basis"),
    (
        (
            ("total-a-reference", "total-b-payload-plus"),
            CapacityBasis.TOTAL_HEAT_LIFT,
        ),
        (
            ("incremental-a-reference", "incremental-b-payload-plus"),
            CapacityBasis.INCREMENTAL_EXTERNAL_LOAD,
        ),
    ),
)
def test_gld_010_same_basis_diffs_match_oracles(
    scenario_ids: tuple[str, str], capacity_basis: CapacityBasis
) -> None:
    _, results = evaluate_results()
    original_results = deepcopy(results)
    diff = compare_scenarios(scenario_ids, results)

    _assert_complete_shape(diff, tuple(sorted(scenario_ids)))
    cells_by_metric = {
        row.metric_id: {cell.scenario_id: cell for cell in row.cells}
        for row in diff.metrics
    }
    for metric_id, (absolute, relative) in PAIR_DELTAS[capacity_basis].items():
        baseline = cells_by_metric[metric_id][scenario_ids[0]]
        candidate = cells_by_metric[metric_id][scenario_ids[1]]
        _assert_available_cell(baseline, 0.0, 0.0)
        _assert_available_cell(candidate, absolute, relative)
    assert results == original_results


def test_gld_010_cross_basis_diff_fails_and_retains_sources() -> None:
    _, results = evaluate_results()
    original_results = deepcopy(results)
    scenario_ids = ("total-a-reference", "incremental-a-reference")

    diff = compare_scenarios(scenario_ids, results)

    assert diff.status is DiffStatus.FAILED
    assert diff.metrics == ()
    assert tuple(item.scenario_id for item in diff.outcomes) == tuple(
        sorted(scenario_ids)
    )
    source_bases = {
        outcome.scenario_id: outcome.stage_balances[0].capacity_basis
        for outcome in diff.outcomes
        if isinstance(outcome, ComparableScenario)
    }
    assert source_bases == {
        "total-a-reference": CapacityBasis.TOTAL_HEAT_LIFT,
        "incremental-a-reference": CapacityBasis.INCREMENTAL_EXTERNAL_LOAD,
    }
    assert len(diff.diagnostics) == 1
    diagnostic = diff.diagnostics[0]
    assert diagnostic.code == "COMPARISON_INCOMPATIBLE_RUN"
    assert diagnostic.path == "/outcomes/incremental-a-reference/basis"
    assert diagnostic.object_id == "incremental-a-reference"
    differing = cast(tuple[str, ...], diagnostic.context["differing_fields"])
    assert differing == ("capacity_basis[stage-4k]",)
    assert results == original_results


def _assert_complete_shape(diff: ScenarioDeltas, scenario_ids: tuple[str, ...]) -> None:
    assert diff.status is DiffStatus.COMPLETE
    assert diff.diagnostics == ()
    assert tuple(item.scenario_id for item in diff.outcomes) == scenario_ids
    assert tuple((row.stage_id, row.metric_id) for row in diff.metrics) == tuple(
        ("stage-4k", metric_id) for metric_id in sorted(MetricId)
    )
    for row in diff.metrics:
        assert row.unit == ("1" if row.metric_id in RATIO_METRICS else "W")
        assert tuple(cell.scenario_id for cell in row.cells) == scenario_ids


def _assert_available_cell(cell: DiffCell, absolute: float, relative: float) -> None:
    assert cell.source_status is SourceValueStatus.AVAILABLE
    assert cell.absolute_delta == close(absolute)
    assert cell.relative_delta == close(relative)
    assert cell.absolute_status is DeltaStatus.AVAILABLE
    assert cell.relative_status is DeltaStatus.AVAILABLE
    assert cell.diagnostic_codes == ()
