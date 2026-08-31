"""Classify saved forward runs without recomputing engineering models."""

from cryoopt.application.optimization_basis import metric_basis
from cryoopt.application.optimization_candidates import CandidateDraft
from cryoopt.application.optimization_metrics import read_optimization_metric
from cryoopt.contracts.diagnostics import Diagnostic, Severity
from cryoopt.contracts.optimization_problem import (
    OptimizationConstraint,
    OptimizationProblem,
)
from cryoopt.contracts.optimization_result import (
    CandidateOutcome,
    CandidateResult,
    CaseRunReference,
    ConstraintResult,
    MetricValue,
    OptionAssignment,
)
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.status import ApplicabilityStatus, CalculationStatus


def classify_candidate_runs(
    problem: OptimizationProblem,
    draft: CandidateDraft,
    runs: tuple[AnalysisRunV2, ...],
) -> CandidateResult:
    """Rebuild a candidate row from its exact ordered required-case runs."""
    expected = tuple(item.case_id for item in problem.required_cases)
    actual = tuple(
        run.study_results.operating_case.case_id
        if run.study_results.operating_case is not None
        else None
        for run in runs
    )
    if actual != expected or draft.project is None:
        raise ValueError("candidate runs do not cover required cases in order")
    if any(run.input.source_project_snapshot != draft.project for run in runs):
        raise ValueError("candidate run source does not match materialized project")
    if len({run.input.project_fingerprint for run in runs}) != 1:
        raise ValueError("candidate cases have different materialized projects")
    by_case = dict(zip(expected, runs, strict=True))
    objectives = tuple(
        read_optimization_metric(item.metric, by_case[item.metric.case_id])
        for item in problem.objectives
    )
    constraint_readings = tuple(
        read_optimization_metric(item.metric, by_case[item.metric.case_id])
        for item in problem.constraints
    )
    constraints = tuple(
        constraint_result(spec, reading.result)
        for spec, reading in zip(problem.constraints, constraint_readings, strict=True)
    )
    case_checks = tuple(
        run.study_results.operating_case.overall_requirements_met
        for run in runs
        if run.study_results.operating_case is not None
    )
    out_of_domain = any(_required_case_out_of_domain(run) for run in runs) or any(
        reading.missing_kind == "out_of_domain"
        for reading in (*objectives, *constraint_readings)
    )
    screening = any(_required_case_screening_only(run) for run in runs)
    outcome: CandidateOutcome
    reason: str | None
    if False in case_checks:
        outcome, reason = "infeasible", "a required operating case is not met"
    elif out_of_domain:
        outcome, reason = "out_of_domain", "a required model is out of domain"
    elif None in case_checks:
        outcome, reason = "unknown", "a required operating case is unproven"
    elif screening:
        outcome, reason = "unknown", "a required stage is incomplete or screening-only"
    elif any(item.result.value is None for item in objectives):
        outcome, reason = "unknown", "an objective value is unavailable"
    elif any(item.met is None for item in constraints):
        outcome, reason = "unknown", "a hard constraint is unavailable"
    elif any(item.met is False for item in constraints):
        outcome, reason = "infeasible", "a hard constraint is not met"
    else:
        outcome, reason = "feasible", None
    return candidate_result(
        problem,
        draft,
        runs,
        tuple(item.result for item in objectives),
        outcome,
        reason,
        () if reason is None else (diagnostic("OPT_CANDIDATE_BLOCKED", reason),),
        constraints=constraints,
    )


def candidate_result(
    problem: OptimizationProblem,
    draft: CandidateDraft,
    runs: tuple[AnalysisRunV2, ...],
    objectives: tuple[MetricValue, ...],
    outcome: CandidateOutcome,
    reason: str | None,
    diagnostics: tuple[Diagnostic, ...],
    *,
    constraints: tuple[ConstraintResult, ...] | None = None,
) -> CandidateResult:
    values = objectives or tuple(
        MetricValue(metric=item.metric, missing_reason=reason or "not evaluated")
        for item in problem.objectives
    )
    checks = (
        constraints
        if constraints is not None
        else tuple(
            constraint_result(
                item,
                MetricValue(
                    metric=item.metric, missing_reason=reason or "not evaluated"
                ),
            )
            for item in problem.constraints
        )
    )
    return CandidateResult(
        candidate_id=draft.candidate_id,
        assignment=tuple(
            OptionAssignment(decision_id=decision_id, option_id=option_id)
            for decision_id, option_id in draft.assignment
        ),
        source_project_fingerprint=draft.source_project_fingerprint,
        materialized_project_fingerprint=(
            runs[0].input.project_fingerprint if runs else None
        ),
        case_runs=tuple(
            CaseRunReference(
                case_id=run.study_results.operating_case.case_id,
                scenario_id=run.input.scenario_id,
                run_id=run.run_id,
                run_artifact_hash=run.checksum,
                run_result_fingerprint=run.result_fingerprint,
                overall_requirements_met=(
                    run.study_results.operating_case.overall_requirements_met
                ),
            )
            for run in runs
            if run.study_results.operating_case is not None
        ),
        objectives=values,
        constraints=checks,
        outcome=outcome,
        reason=reason,
        diagnostics=diagnostics,
    )


def enforce_shared_metric_basis(
    problem: OptimizationProblem,
    candidates: tuple[CandidateResult, ...],
    runs: tuple[AnalysisRunV2, ...],
) -> tuple[CandidateResult, ...]:
    """Do not rank a set whose feasible metric meanings disagree."""
    by_hash = {run.checksum: run for run in runs}
    metrics = tuple(item.metric for item in problem.objectives) + tuple(
        item.metric for item in problem.constraints
    )
    bases: set[tuple[tuple[object, ...], ...]] = set()
    for candidate in candidates:
        if candidate.outcome != "feasible":
            continue
        by_case = {
            reference.case_id: by_hash[reference.run_artifact_hash]
            for reference in candidate.case_runs
        }
        bases.add(
            tuple(metric_basis(metric, by_case[metric.case_id]) for metric in metrics)
        )
    if len(bases) <= 1:
        return candidates
    reason = "candidate metric or cost bases differ across feasible designs"
    adjusted: list[CandidateResult] = []
    for candidate in candidates:
        if candidate.outcome != "feasible":
            adjusted.append(candidate)
            continue
        document = candidate.model_dump()
        document.update(
            outcome="incomparable",
            reason=reason,
            diagnostics=(
                *candidate.diagnostics,
                diagnostic("OPT_BASIS_MISMATCH", reason),
            ),
        )
        adjusted.append(CandidateResult.model_validate(document))
    return tuple(adjusted)


def _required_case_out_of_domain(run: AnalysisRunV2) -> bool:
    case = run.input.calculation_scenario_snapshot.operating_case
    if case is None:
        return False
    stages = {item.stage_id: item for item in run.stage_balances}
    if any(
        stages[stage_id].applicability_status is ApplicabilityStatus.OUT_OF_DOMAIN
        for stage_id in case.required_stage_ids
        if stage_id in stages
    ):
        return True
    studies = run.study_results
    if "circulation" in case.required_study_constraints and (
        studies.circulation is not None
        and studies.circulation.outcome.state == "out_of_domain"
    ):
        return True
    return bool(
        set(case.required_study_constraints)
        & {"qubit_population", "readout_occupation"}
        and studies.device is not None
        and studies.device.outcome.state == "out_of_domain"
    )


def _required_case_screening_only(run: AnalysisRunV2) -> bool:
    case = run.input.calculation_scenario_snapshot.operating_case
    if case is None:
        return True
    stages = {item.stage_id: item for item in run.stage_balances}
    return any(
        stage_id not in stages
        or stages[stage_id].calculation_status is not CalculationStatus.COMPLETE
        or stages[stage_id].applicability_status is not ApplicabilityStatus.APPLICABLE
        for stage_id in case.required_stage_ids
    )


def constraint_result(
    constraint: OptimizationConstraint, metric: MetricValue
) -> ConstraintResult:
    value = metric.value
    met = (
        None
        if value is None
        else value <= constraint.bound + constraint.absolute_tolerance
        if constraint.relation == "le"
        else value >= constraint.bound - constraint.absolute_tolerance
    )
    return ConstraintResult(constraint=constraint, metric_value=metric, met=met)


def diagnostic(code: str, reason: str) -> Diagnostic:
    return Diagnostic(code=code, severity=Severity.ERROR, message=reason[:1000])


__all__ = [
    "candidate_result",
    "classify_candidate_runs",
    "enforce_shared_metric_basis",
]
