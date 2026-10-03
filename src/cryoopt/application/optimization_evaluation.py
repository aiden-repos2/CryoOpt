"""Evaluate bounded candidates through the existing project analyzer."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from hashlib import sha256

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.optimization_candidate_results import (
    candidate_result,
    classify_candidate_runs,
    enforce_shared_metric_basis,
)
from cryoopt.application.optimization_candidates import (
    CandidateDraft,
    materialize_candidates,
)
from cryoopt.application.run_context import RunContext
from cryoopt.catalogs.registry import CatalogRegistry
from cryoopt.contracts.diagnostics import Diagnostic, Severity
from cryoopt.contracts.optimization_problem import OptimizationProblem
from cryoopt.contracts.optimization_result import CandidateOutcome, CandidateResult
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.validation import ValidationReport
from cryoopt.io.run_json import analysis_run_json


@dataclass(frozen=True, slots=True)
class OptimizationEvaluation:
    candidates: tuple[CandidateResult, ...]
    runs: tuple[AnalysisRunV2, ...]
    cancelled: bool = False
    unverified: bool = False


def evaluate_optimization(
    problem: OptimizationProblem,
    input_projects: Mapping[str, SystemProjectV2],
    *,
    catalog_registry: CatalogRegistry | None = None,
    context: RunContext | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> OptimizationEvaluation:
    """Analyze each whole design; cancellation discards partial search results."""
    drafts = materialize_candidates(problem, input_projects)
    candidates: list[CandidateResult] = []
    runs: list[AnalysisRunV2] = []
    unverified = False
    for draft in drafts:
        if cancelled is not None and cancelled():
            return OptimizationEvaluation((), (), cancelled=True)
        result, produced = _evaluate_candidate(
            problem,
            draft,
            catalog_registry=catalog_registry,
            context=context,
        )
        candidates.append(result)
        runs.extend(produced)
        unverified |= draft.project is not None and not produced
    return OptimizationEvaluation(
        enforce_shared_metric_basis(problem, tuple(candidates), tuple(runs)),
        tuple(runs),
        unverified=unverified,
    )


def _evaluate_candidate(
    problem: OptimizationProblem,
    draft: CandidateDraft,
    *,
    catalog_registry: CatalogRegistry | None,
    context: RunContext | None,
) -> tuple[CandidateResult, tuple[AnalysisRunV2, ...]]:
    if draft.project is None:
        return _blocked(
            problem,
            draft,
            draft.outcome or "invalid",
            draft.reason or "candidate project cannot be materialized",
            draft.diagnostics,
        ), ()
    project_bytes = draft.project.model_dump_json().encode()
    produced: list[AnalysisRunV2] = []
    for case in problem.required_cases:
        scenario = next(
            item
            for item in draft.project.scenarios
            if item.operating_case is not None
            and item.operating_case.case_id == case.case_id
        )
        run_context = _case_context(context, problem, draft, case.case_id)
        try:
            outcome = analyze_project_bytes(
                project_bytes,
                scenario_id=scenario.scenario_id,
                source_name=f"{draft.candidate_id}.json",
                catalog_registry=catalog_registry,
                context=run_context,
            )
        except Exception as exc:
            reason = f"case {case.case_id} evaluation failed: {type(exc).__name__}"
            return _blocked(
                problem,
                draft,
                "evaluation_failed",
                reason,
                (_diagnostic("OPT_EVALUATION_FAILED", reason),),
            ), ()
        if isinstance(outcome, ValidationReport):
            kind: CandidateOutcome = (
                "invalid" if outcome.status == "invalid" else "evaluation_failed"
            )
            reason = f"case {case.case_id} failed project validation"
            diagnostics = outcome.diagnostics
            if not any(item.severity is Severity.ERROR for item in diagnostics):
                diagnostics += (_diagnostic("OPT_VALIDATION_UNVERIFIED", reason),)
            return _blocked(problem, draft, kind, reason, diagnostics), ()
        if not isinstance(outcome, AnalysisRunV2):
            reason = f"case {case.case_id} produced a non-version-two run"
            return _blocked(
                problem,
                draft,
                "evaluation_failed",
                reason,
                (_diagnostic("OPT_RUN_VERSION_INVALID", reason),),
            ), ()
        try:
            analysis_run_json(outcome)
        except ValueError as exc:
            reason = f"case {case.case_id} run failed integrity: {exc}"
            return _blocked(
                problem,
                draft,
                "evaluation_failed",
                reason,
                (_diagnostic("OPT_RUN_INTEGRITY_FAILED", reason),),
            ), ()
        produced.append(outcome)
    complete = tuple(produced)
    return classify_candidate_runs(problem, draft, complete), complete


def _blocked(
    problem: OptimizationProblem,
    draft: CandidateDraft,
    outcome: CandidateOutcome,
    reason: str,
    diagnostics: tuple[Diagnostic, ...],
) -> CandidateResult:
    return candidate_result(problem, draft, (), (), outcome, reason, diagnostics)


def _case_context(
    context: RunContext | None,
    problem: OptimizationProblem,
    draft: CandidateDraft,
    case_id: str,
) -> RunContext | None:
    if context is None:
        return None
    identity = f"{context.run_id}|{problem.problem_id}|{draft.candidate_id}|{case_id}"
    run_id = f"run-{sha256(identity.encode()).hexdigest()[:32]}"
    return replace(context, run_id=run_id)


def _diagnostic(code: str, reason: str) -> Diagnostic:
    return Diagnostic(code=code, severity=Severity.ERROR, message=reason[:1000])


__all__ = ["OptimizationEvaluation", "evaluate_optimization"]
