"""Cross-check saved optimization choices against their pinned forward runs."""

from collections.abc import Mapping

from cryoopt.application.optimization_candidate_results import (
    candidate_result,
    classify_candidate_runs,
    enforce_shared_metric_basis,
)
from cryoopt.application.optimization_candidates import (
    CandidateDraft,
    materialize_candidates,
)
from cryoopt.application.optimization_ranking import pareto_front, select_best
from cryoopt.application.optimization_workflow import OptimizationStudy
from cryoopt.contracts.diagnostics import Severity
from cryoopt.contracts.optimization_problem import InputProjectRef, OptimizationProblem
from cryoopt.contracts.optimization_result import CandidateResult, OptionAssignment
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.io.fingerprints import input_fingerprint
from cryoopt.io.optimization_integrity import verify_optimization_result
from cryoopt.io.run_json import analysis_run_json
from cryoopt.normalization.project import normalize_authored_project


class OptimizationStudyError(ValueError):
    """Saved decisions and their source runs are not mutually consistent."""


def verify_optimization_study(study: OptimizationStudy) -> None:
    """Verify exact sources, run links, metric values and winner/frontier."""
    problem, result = study.problem, study.result
    verify_optimization_result(problem, result)
    _verify_inputs(problem, study.input_projects)
    if result.completion_status == "cancelled":
        if study.runs:
            raise OptimizationStudyError("cancelled study contains forward runs")
        return
    drafts = materialize_candidates(problem, study.input_projects)
    if len(drafts) != len(result.candidates):
        raise OptimizationStudyError("saved candidate domain is incomplete")
    run_by_id = _verified_runs(study.runs)
    used_runs: set[str] = set()
    reconstructed: list[CandidateResult] = []
    complete_rows: set[str] = set()
    unverified_count = 0
    for draft, candidate in zip(drafts, result.candidates, strict=True):
        _verify_assignment(draft, candidate)
        linked = _linked_runs(problem, draft, candidate, run_by_id, used_runs)
        if linked:
            reconstructed.append(classify_candidate_runs(problem, draft, linked))
            complete_rows.add(candidate.candidate_id)
        elif draft.project is None:
            if draft.outcome is None or draft.reason is None:
                raise OptimizationStudyError("invalid candidate lacks a cause")
            reconstructed.append(
                candidate_result(
                    problem,
                    draft,
                    (),
                    (),
                    draft.outcome,
                    draft.reason,
                    draft.diagnostics,
                )
            )
            complete_rows.add(candidate.candidate_id)
        else:
            if result.completion_status != "complete_unverified":
                raise OptimizationStudyError(
                    "complete study cannot be verified for save or export: a "
                    "materializable candidate lacks verifiable forward runs; inspect "
                    "its live diagnostics and rerun"
                )
            _verify_unverified_failure(problem, draft, candidate)
            reconstructed.append(candidate)
            unverified_count += 1
    if bool(unverified_count) != (result.completion_status == "complete_unverified"):
        raise OptimizationStudyError("saved completion status misstates run evidence")
    if used_runs != set(run_by_id):
        raise OptimizationStudyError("study contains unreferenced forward runs")
    expected = enforce_shared_metric_basis(problem, tuple(reconstructed), study.runs)
    for saved, derived in zip(result.candidates, expected, strict=True):
        if saved.candidate_id in complete_rows and saved != derived:
            raise OptimizationStudyError(
                f"candidate {saved.candidate_id} differs from linked run values"
            )
    if result.completion_status == "complete_unverified":
        if result.selected_candidate_id is not None or result.pareto_candidate_ids:
            raise OptimizationStudyError("unverified study cannot select a design")
        return
    if len(problem.objectives) == 1:
        winner = select_best(expected, problem.objectives)
        if result.selected_candidate_id != winner or result.pareto_candidate_ids:
            raise OptimizationStudyError("saved optimum differs from exact ranking")
    else:
        frontier = pareto_front(expected, problem.objectives)
        if result.pareto_candidate_ids != frontier or result.selected_candidate_id:
            raise OptimizationStudyError("saved frontier differs from exact ranking")


def _verify_unverified_failure(
    problem: OptimizationProblem, draft: CandidateDraft, candidate: CandidateResult
) -> None:
    if (
        candidate.outcome not in {"invalid", "evaluation_failed"}
        or not candidate.reason
        or not any(item.severity is Severity.ERROR for item in candidate.diagnostics)
        or candidate
        != candidate_result(
            problem,
            draft,
            (),
            (),
            candidate.outcome,
            candidate.reason,
            candidate.diagnostics,
        )
    ):
        raise OptimizationStudyError(
            "unverified candidate must retain only its diagnosed failure and "
            "missing-value placeholders"
        )


def _references(problem: OptimizationProblem) -> tuple[InputProjectRef, ...]:
    if problem.mode == "generated_cable":
        assert problem.source_project is not None
        return (problem.source_project,)
    return tuple(option.project for option in problem.authored_designs)


def _verify_inputs(
    problem: OptimizationProblem, projects: Mapping[str, SystemProjectV2]
) -> None:
    references = _references(problem)
    if set(projects) != {ref.project_fingerprint for ref in references}:
        raise OptimizationStudyError("input project set differs from problem pins")
    for reference in references:
        project = projects[reference.project_fingerprint]
        if project.project_id != reference.project_id or (
            input_fingerprint(normalize_authored_project(project))
            != reference.project_fingerprint
        ):
            raise OptimizationStudyError("input project fingerprint is inconsistent")


def _verified_runs(runs: tuple[AnalysisRunV2, ...]) -> dict[str, AnalysisRunV2]:
    by_id: dict[str, AnalysisRunV2] = {}
    for run in runs:
        analysis_run_json(run)
        if run.run_id in by_id:
            raise OptimizationStudyError("forward run IDs must be unique")
        by_id[run.run_id] = run
    return by_id


def _verify_assignment(draft: CandidateDraft, candidate: CandidateResult) -> None:
    assignment = tuple(
        OptionAssignment(decision_id=kind, option_id=option_id)
        for kind, option_id in draft.assignment
    )
    if (
        candidate.candidate_id != draft.candidate_id
        or candidate.assignment != assignment
        or candidate.source_project_fingerprint != draft.source_project_fingerprint
    ):
        raise OptimizationStudyError("saved candidate assignment differs from domain")


def _linked_runs(
    problem: OptimizationProblem,
    draft: CandidateDraft,
    candidate: CandidateResult,
    runs: dict[str, AnalysisRunV2],
    used: set[str],
) -> tuple[AnalysisRunV2, ...]:
    if not candidate.case_runs:
        return ()
    if draft.project is None or len(candidate.case_runs) != len(problem.required_cases):
        raise OptimizationStudyError("candidate contains a partial case-run set")
    fingerprint = input_fingerprint(normalize_authored_project(draft.project))
    if candidate.materialized_project_fingerprint != fingerprint:
        raise OptimizationStudyError("materialized project fingerprint differs")
    by_case = {
        scenario.operating_case.case_id: scenario.scenario_id
        for scenario in draft.project.scenarios
        if scenario.operating_case is not None
    }
    ordered: list[AnalysisRunV2] = []
    for required, reference in zip(
        problem.required_cases, candidate.case_runs, strict=True
    ):
        run = runs.get(reference.run_id)
        if run is None or reference.run_id in used:
            raise OptimizationStudyError("candidate run is missing or reused")
        used.add(reference.run_id)
        case = run.study_results.operating_case
        if (
            reference.case_id != required.case_id
            or reference.scenario_id != by_case.get(required.case_id)
            or run.input.scenario_id != reference.scenario_id
            or run.input.project_fingerprint != fingerprint
            or run.checksum != reference.run_artifact_hash
            or run.result_fingerprint != reference.run_result_fingerprint
            or case is None
            or case.case_id != required.case_id
            or case.overall_requirements_met != reference.overall_requirements_met
        ):
            raise OptimizationStudyError("candidate run reference disagrees with run")
        ordered.append(run)
    return tuple(ordered)


__all__ = ["OptimizationStudyError", "verify_optimization_study"]
