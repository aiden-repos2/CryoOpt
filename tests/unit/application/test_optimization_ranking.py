"""Hand-enumerated exact optima and nondominated finite choices."""

import pytest

from cryoopt.application.optimization_ranking import pareto_front, select_best
from cryoopt.contracts.optimization_problem import MetricTarget, OptimizationObjective
from cryoopt.contracts.optimization_result import (
    CandidateResult,
    CaseRunReference,
    MetricValue,
    OptionAssignment,
)

_DIGEST = "sha256:" + "0" * 64
_LOAD = MetricTarget(
    metric_id="stage_cooling_required_w", case_id="nominal", target_id="mxc"
)
_COST = MetricTarget(metric_id="ownership_total", case_id="nominal")
_MARGIN = MetricTarget(metric_id="smallest_stage_margin_w", case_id="nominal")


def _candidate(
    candidate_id: str,
    option_id: str,
    metrics: tuple[MetricTarget, ...],
    values: tuple[float | None, ...],
    outcome: str = "feasible",
) -> CandidateResult:
    data = {
        "candidate_id": candidate_id,
        "assignment": (OptionAssignment(decision_id="design", option_id=option_id),),
        "source_project_fingerprint": _DIGEST,
        "materialized_project_fingerprint": _DIGEST,
        "case_runs": (
            CaseRunReference(
                case_id="nominal",
                scenario_id="nominal",
                run_id=f"run-{candidate_id}",
                run_artifact_hash=_DIGEST,
                run_result_fingerprint=_DIGEST,
                overall_requirements_met=True,
            ),
        ),
        "objectives": tuple(
            MetricValue(
                metric=metric,
                value=value,
                missing_reason="No complete cost basis" if value is None else None,
            )
            for metric, value in zip(metrics, values, strict=True)
        ),
        "outcome": outcome,
        "reason": None if outcome == "feasible" else "Not an eligible design",
    }
    return CandidateResult.model_validate(data)


def test_exact_single_objective_selection() -> None:
    candidates = (
        _candidate("candidate-a", "zulu", (_LOAD,), (5,)),
        _candidate("candidate-b", "bravo", (_LOAD,), (6,)),
        _candidate("candidate-d", "alpha", (_LOAD,), (5,)),
        _candidate("candidate-e", "able", (_LOAD,), (0,), "infeasible"),
    )
    objective = (OptimizationObjective(metric=_LOAD, direction="min"),)
    assert select_best(candidates, objective) == "candidate-d"
    assert select_best(tuple(reversed(candidates)), objective) == "candidate-d"


def test_unique_single_objective_optimum() -> None:
    candidates = (
        _candidate("candidate-a", "alpha", (_COST,), (9,)),
        _candidate("candidate-b", "bravo", (_COST,), (7,)),
        _candidate("candidate-c", "charlie", (_COST,), (11,)),
    )
    assert select_best(
        candidates, (OptimizationObjective(metric=_COST, direction="min"),)
    ) == "candidate-b"


def test_maximization_uses_exact_saved_values() -> None:
    candidates = (
        _candidate("a", "alpha", (_MARGIN,), (3.0,)),
        _candidate("b", "bravo", (_MARGIN,), (3.0000000001,)),
    )
    assert select_best(
        candidates, (OptimizationObjective(metric=_MARGIN, direction="max"),)
    ) == "b"


def test_hand_enumerated_front_retains_exact_ties() -> None:
    # A/D tie; B trades cost for load; C is dominated. E and F cannot win.
    candidates = (
        _candidate("candidate-a", "zulu", (_LOAD, _COST), (5, 9)),
        _candidate("candidate-b", "bravo", (_LOAD, _COST), (6, 7)),
        _candidate("candidate-c", "charlie", (_LOAD, _COST), (7, 11)),
        _candidate("candidate-d", "alpha", (_LOAD, _COST), (5, 9)),
        _candidate("candidate-e", "able", (_LOAD, _COST), (0, 0), "infeasible"),
        _candidate("candidate-f", "foxtrot", (_LOAD, _COST), (4, None), "unknown"),
    )
    objectives = (
        OptimizationObjective(metric=_LOAD, direction="min"),
        OptimizationObjective(metric=_COST, direction="min"),
    )
    expected = ("candidate-d", "candidate-b", "candidate-a")
    assert pareto_front(candidates, objectives) == expected
    assert pareto_front(tuple(reversed(candidates)), objectives) == expected


def test_three_objective_front_respects_mixed_directions() -> None:
    candidates = (
        _candidate("a", "alpha", (_LOAD, _COST, _MARGIN), (5, 10, 3)),
        _candidate("b", "bravo", (_LOAD, _COST, _MARGIN), (6, 9, 4)),
        _candidate("c", "charlie", (_LOAD, _COST, _MARGIN), (7, 11, 2)),
    )
    objectives = (
        OptimizationObjective(metric=_LOAD, direction="min"),
        OptimizationObjective(metric=_COST, direction="min"),
        OptimizationObjective(metric=_MARGIN, direction="max"),
    )
    assert pareto_front(candidates, objectives) == ("a", "b")


def test_no_eligible_candidate_has_no_recommendation() -> None:
    candidates = (_candidate("a", "alpha", (_COST,), (0,), "unknown"),)
    assert select_best(
        candidates, (OptimizationObjective(metric=_COST, direction="min"),)
    ) is None
    assert pareto_front(
        candidates,
        (
            OptimizationObjective(metric=_COST, direction="min"),
            OptimizationObjective(metric=_LOAD, direction="min"),
        ),
    ) == ()


def test_feasible_candidate_with_wrong_objective_is_not_silently_ranked() -> None:
    candidates = (_candidate("a", "alpha", (_LOAD,), (5,)),)
    with pytest.raises(ValueError, match="missing or misordered"):
        select_best(
            candidates, (OptimizationObjective(metric=_COST, direction="min"),)
        )
