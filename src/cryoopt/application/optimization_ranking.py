"""Exact ranking of eligible, comparable finite optimization candidates."""

from collections.abc import Sequence

from cryoopt.contracts.optimization_problem import OptimizationObjective
from cryoopt.contracts.optimization_result import CandidateResult


def _tie_key(candidate: CandidateResult) -> tuple[tuple[str, ...], str]:
    return (
        tuple(item.option_id for item in candidate.assignment),
        candidate.candidate_id,
    )


def _eligible_vectors(
    candidates: Sequence[CandidateResult],
    objectives: Sequence[OptimizationObjective],
) -> tuple[tuple[CandidateResult, tuple[float, ...]], ...]:
    if not 1 <= len(objectives) <= 3:
        raise ValueError("ranking requires one to three objectives")
    eligible: list[tuple[CandidateResult, tuple[float, ...]]] = []
    for candidate in candidates:
        if candidate.outcome != "feasible":
            continue
        if len(candidate.objectives) != len(objectives):
            raise ValueError(
                "feasible candidate objective count does not match problem"
            )
        values: list[float] = []
        for actual, expected in zip(candidate.objectives, objectives, strict=True):
            if actual.metric != expected.metric or actual.value is None:
                raise ValueError(
                    "feasible candidate objective is missing or misordered"
                )
            values.append(actual.value)
        eligible.append((candidate, tuple(values)))
    return tuple(eligible)


def select_best(
    candidates: Sequence[CandidateResult],
    objectives: Sequence[OptimizationObjective],
) -> str | None:
    """Select one feasible candidate; exact ties follow declared option IDs."""
    if len(objectives) != 1:
        raise ValueError("single-objective selection requires exactly one objective")
    eligible = _eligible_vectors(candidates, objectives)
    if not eligible:
        return None
    direction = objectives[0].direction
    winner = min(
        eligible,
        key=lambda item: (
            item[1][0] if direction == "min" else -item[1][0],
            _tie_key(item[0]),
        ),
    )
    return winner[0].candidate_id


def _dominates(
    candidate: tuple[float, ...],
    other: tuple[float, ...],
    objectives: Sequence[OptimizationObjective],
) -> bool:
    strictly_better = False
    for value, other_value, objective in zip(candidate, other, objectives, strict=True):
        if objective.direction == "min":
            if value > other_value:
                return False
            strictly_better |= value < other_value
        else:
            if value < other_value:
                return False
            strictly_better |= value > other_value
    return strictly_better


def pareto_front(
    candidates: Sequence[CandidateResult],
    objectives: Sequence[OptimizationObjective],
) -> tuple[str, ...]:
    """Return every feasible nondominated choice in declared-option order."""
    if len(objectives) not in (2, 3):
        raise ValueError("Pareto filtering requires two or three objectives")
    eligible = _eligible_vectors(candidates, objectives)
    front = (
        candidate
        for candidate, values in eligible
        if not any(
            _dominates(other_values, values, objectives)
            for other, other_values in eligible
            if other.candidate_id != candidate.candidate_id
        )
    )
    return tuple(item.candidate_id for item in sorted(front, key=_tie_key))
