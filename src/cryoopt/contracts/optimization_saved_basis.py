"""Read source-linked cost basis from existing sealed candidate runs."""

from collections.abc import Mapping
from dataclasses import dataclass

from cryoopt.contracts.optimization_problem import OptimizationProblem
from cryoopt.contracts.optimization_result import OptimizationResult
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.study_results import CostStudyResult


@dataclass(frozen=True, slots=True)
class SavedCostBasis:
    run: AnalysisRunV2
    cost: CostStudyResult

    @property
    def identity(self) -> tuple[str, int, float]:
        return self.cost.currency, self.cost.price_year, self.cost.horizon_years


def saved_cost_bases(
    problem: OptimizationProblem,
    result: OptimizationResult,
    runs: Mapping[str, AnalysisRunV2] | None,
) -> dict[tuple[str, int], SavedCostBasis]:
    """Find cost records for declared objectives, verifying every used run link."""
    if runs is None:
        return {}
    bases: dict[tuple[str, int], SavedCostBasis] = {}
    for candidate in result.candidates:
        refs = {item.case_id: item for item in candidate.case_runs}
        for index, objective in enumerate(problem.objectives):
            if objective.metric.metric_id != "ownership_total":
                continue
            reference = refs.get(objective.metric.case_id)
            if reference is None:
                if candidate.outcome == "feasible":
                    raise ValueError("feasible ownership objective lacks a case run")
                continue
            run = runs.get(reference.run_id)
            if run is None:
                raise ValueError(f"missing saved optimization run: {reference.run_id}")
            if (
                run.checksum != reference.run_artifact_hash
                or run.result_fingerprint != reference.run_result_fingerprint
                or run.run_id != reference.run_id
            ):
                raise ValueError("saved optimization run differs from its reference")
            cost = run.study_results.cost
            if cost is None:
                if candidate.objectives[index].value is not None:
                    raise ValueError("recorded ownership objective lacks a cost result")
                continue
            expected = candidate.objectives[index].value
            if expected is not None and cost.ownership_total != expected:
                raise ValueError("recorded ownership objective differs from linked run")
            bases[(candidate.candidate_id, index)] = SavedCostBasis(run, cost)
    for index, objective in enumerate(problem.objectives):
        if objective.metric.metric_id != "ownership_total":
            continue
        feasible = tuple(
            candidate
            for candidate in result.candidates
            if candidate.outcome == "feasible"
        )
        if any((candidate.candidate_id, index) not in bases for candidate in feasible):
            raise ValueError("feasible ownership objective lacks a verified cost basis")
        identities = {
            bases[(candidate.candidate_id, index)].identity for candidate in feasible
        }
        if len(identities) > 1:
            raise ValueError("feasible ownership costs have incomparable bases")
    return bases


__all__ = ["SavedCostBasis", "saved_cost_bases"]
