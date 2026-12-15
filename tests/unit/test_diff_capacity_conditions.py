"""Capacity-source warnings do not claim unmeasured condition equivalence."""

from dataclasses import replace

import pytest
from tests.unit.diff_support import scenario

from cryoopt.analysis.diff_models import (
    CapacitySourceConditions,
    ComparableScenario,
    DiffStatus,
    MetricId,
)
from cryoopt.analysis.scenario_diff import compare_named_scenarios
from cryoopt.contracts.capacity import CapacityBasis


def _conditioned(
    scenario_id: str,
    *,
    source: tuple[str, ...] = ("source-a",),
    held: tuple[str, ...] = ("held-a",),
    capacity_w: float = 10.0,
) -> ComparableScenario:
    return replace(
        scenario(scenario_id, capacity_w=capacity_w),
        capacity_conditions=(CapacitySourceConditions("stage-a", source, held),),
    )


@pytest.mark.parametrize(
    ("source", "held", "fields"),
    (
        (("source-b",), ("held-a",), ["source_conditions"]),
        (("source-a",), ("held-b",), ["held_constant_conditions"]),
        (
            ("source-b",),
            ("held-b",),
            ["source_conditions", "held_constant_conditions"],
        ),
    ),
)
def test_distinct_source_conditions_warn_without_suppressing_authored_delta(
    source: tuple[str, ...], held: tuple[str, ...], fields: list[str]
) -> None:
    baseline = _conditioned("baseline")
    candidate = _conditioned("candidate", source=source, held=held, capacity_w=12.0)

    result = compare_named_scenarios(
        (candidate, baseline), baseline_scenario_id="baseline"
    )

    assert result.status is DiffStatus.COMPLETE
    assert result == compare_named_scenarios(
        (baseline, candidate), baseline_scenario_id="baseline"
    )
    warnings = [
        item
        for item in result.diagnostics
        if item.code == "COMPARISON_CAPACITY_CONDITIONS_DIFFER"
    ]
    assert len(warnings) == 1
    assert warnings[0].path == "/outcomes/candidate/capacity/stage-a"
    assert warnings[0].context["differing_fields"] == fields
    capacity = next(row for row in result.metrics if row.metric_id is MetricId.CAPACITY)
    candidate_cell = next(
        cell for cell in capacity.cells if cell.scenario_id == "candidate"
    )
    assert candidate_cell.absolute_delta == 2.0


def test_matching_conditions_do_not_warn_even_when_authored_capacity_differs() -> None:
    result = compare_named_scenarios(
        (_conditioned("candidate", capacity_w=12.0), _conditioned("baseline")),
        baseline_scenario_id="baseline",
    )

    assert result.status is DiffStatus.COMPLETE
    assert all(
        item.code != "COMPARISON_CAPACITY_CONDITIONS_DIFFER"
        for item in result.diagnostics
    )


def test_condition_order_is_not_treated_as_a_physical_difference() -> None:
    baseline = _conditioned(
        "baseline", source=("source-a", "source-b"), held=("held-a", "held-b")
    )
    candidate = _conditioned(
        "candidate", source=("source-b", "source-a"), held=("held-b", "held-a")
    )

    result = compare_named_scenarios(
        (baseline, candidate), baseline_scenario_id="baseline"
    )

    assert result.status is DiffStatus.COMPLETE
    assert all(
        item.code != "COMPARISON_CAPACITY_CONDITIONS_DIFFER"
        for item in result.diagnostics
    )


def test_capacity_basis_mismatch_still_fails_before_condition_warnings() -> None:
    baseline = _conditioned("baseline")
    candidate = _conditioned("candidate", source=("source-b",))
    stage = candidate.stage_balances[0].model_copy(
        update={"capacity_basis": CapacityBasis.INCREMENTAL_EXTERNAL_LOAD}
    )
    candidate = replace(candidate, stage_balances=(stage,))

    result = compare_named_scenarios(
        (baseline, candidate), baseline_scenario_id="baseline"
    )

    assert result.status is DiffStatus.FAILED
    assert result.metrics == ()
    assert {item.code for item in result.diagnostics} == {"COMPARISON_INCOMPATIBLE_RUN"}
