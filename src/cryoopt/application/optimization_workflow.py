"""Evaluate the supplied designs and save the search result."""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from cryoopt.application.optimization_evaluation import evaluate_optimization
from cryoopt.application.optimization_ranking import pareto_front, select_best
from cryoopt.application.run_context import RunContext
from cryoopt.catalogs.registry import CatalogRegistry
from cryoopt.contracts.optimization_problem import OptimizationProblem
from cryoopt.contracts.optimization_result import OptimizationResult
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.io.optimization_integrity import (
    optimization_problem_fingerprint,
    seal_optimization_result,
)

_UNSEALED = "sha256:" + "0" * 64


@dataclass(frozen=True, slots=True)
class OptimizationStudy:
    problem: OptimizationProblem
    input_projects: Mapping[str, SystemProjectV2]
    result: OptimizationResult
    runs: tuple[AnalysisRunV2, ...]
    source_paths: Mapping[str, Path] | None = None
    bundled_catalog_paths: Mapping[tuple[str, str], Path] | None = None
    bundle_path: Path | None = None


def run_optimization(
    problem: OptimizationProblem,
    input_projects: Mapping[str, SystemProjectV2],
    *,
    catalog_registry: CatalogRegistry | None = None,
    context: RunContext | None = None,
    cancelled: Callable[[], bool] | None = None,
    source_paths: Mapping[str, Path] | None = None,
    bundled_catalog_paths: Mapping[tuple[str, str], Path] | None = None,
) -> OptimizationStudy:
    """Evaluate the full declared domain; cancellation publishes no partial rows."""
    evaluation = evaluate_optimization(
        problem,
        input_projects,
        catalog_registry=catalog_registry,
        context=context,
        cancelled=cancelled,
    )
    candidates = evaluation.candidates
    selected = None
    front: tuple[str, ...] = ()
    if not evaluation.cancelled and not evaluation.unverified:
        if len(problem.objectives) == 1:
            selected = select_best(candidates, problem.objectives)
        else:
            front = pareto_front(candidates, problem.objectives)
    draft = OptimizationResult(
        result_id=f"optimization-{uuid.uuid4().hex}",
        problem_fingerprint=optimization_problem_fingerprint(problem),
        candidates=candidates,
        selected_candidate_id=selected,
        pareto_candidate_ids=front,
        combination_count=problem.combination_count,
        evaluated_count=len(candidates),
        completion_status=(
            "cancelled"
            if evaluation.cancelled
            else "complete_unverified"
            if evaluation.unverified
            else "complete"
        ),
        result_fingerprint=_UNSEALED,
        artifact_hash=_UNSEALED,
    )
    result = seal_optimization_result(problem, draft)
    return OptimizationStudy(
        problem,
        dict(input_projects),
        result,
        evaluation.runs,
        dict(source_paths) if source_paths is not None else None,
        dict(bundled_catalog_paths) if bundled_catalog_paths is not None else None,
    )


__all__ = ["OptimizationStudy", "run_optimization"]
