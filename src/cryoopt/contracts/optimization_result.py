"""Saved candidate outcomes and selection references for a finite study."""

from itertools import product
from typing import Literal

from pydantic import Field, FiniteFloat, model_validator

from cryoopt.contracts.base import CheckedRecord, FrozenContract
from cryoopt.contracts.diagnostics import Diagnostic, Severity
from cryoopt.contracts.identifiers import Identifier, Sha256Digest, Version
from cryoopt.contracts.optimization_problem import (
    MetricTarget,
    OptimizationConstraint,
    OptimizationProblem,
)

CandidateOutcome = Literal[
    "feasible",
    "infeasible",
    "unknown",
    "invalid",
    "out_of_domain",
    "incomparable",
    "evaluation_failed",
]


class OptionAssignment(FrozenContract):
    decision_id: Literal["construction", "count", "design"]
    option_id: Identifier


class CaseRunReference(FrozenContract):
    case_id: Identifier
    scenario_id: Identifier
    run_id: Identifier
    run_artifact_hash: Sha256Digest = Field(title="Run checksum")
    run_result_fingerprint: Sha256Digest
    overall_requirements_met: bool | None


class MetricValue(FrozenContract):
    metric: MetricTarget
    value: FiniteFloat | None = None
    missing_reason: str | None = Field(default=None, min_length=1, max_length=1000)

    @model_validator(mode="after")
    def require_value_or_reason(self) -> "MetricValue":
        if (self.value is None) == (self.missing_reason is None):
            raise ValueError("metric must contain one value or one missing reason")
        return self


class ConstraintResult(FrozenContract):
    constraint: OptimizationConstraint
    metric_value: MetricValue
    met: bool | None

    @model_validator(mode="after")
    def check_bound(self) -> "ConstraintResult":
        if self.metric_value.metric != self.constraint.metric:
            raise ValueError("constraint result targets a different metric")
        value = self.metric_value.value
        expected = (
            None
            if value is None
            else value <= self.constraint.bound + self.constraint.absolute_tolerance
            if self.constraint.relation == "le"
            else value >= self.constraint.bound - self.constraint.absolute_tolerance
        )
        if self.met is not expected:
            raise ValueError("constraint result disagrees with bound and tolerance")
        return self


class CandidateResult(FrozenContract):
    candidate_id: Identifier
    assignment: tuple[OptionAssignment, ...]
    source_project_fingerprint: Sha256Digest
    materialized_project_fingerprint: Sha256Digest | None = None
    case_runs: tuple[CaseRunReference, ...] = ()
    objectives: tuple[MetricValue, ...] = ()
    constraints: tuple[ConstraintResult, ...] = ()
    outcome: CandidateOutcome
    reason: str | None = Field(default=None, max_length=1000)
    diagnostics: tuple[Diagnostic, ...] = ()

    @model_validator(mode="after")
    def validate_outcome(self) -> "CandidateResult":
        if self.outcome == "feasible":
            if self.materialized_project_fingerprint is None or not self.case_runs:
                raise ValueError("feasible candidate requires a project and runs")
            if any(run.overall_requirements_met is not True for run in self.case_runs):
                raise ValueError("feasible candidate requires passed operating cases")
            if not self.objectives or any(
                value.value is None for value in self.objectives
            ):
                raise ValueError("feasible candidate requires objective values")
            if any(result.met is not True for result in self.constraints):
                raise ValueError("feasible candidate requires passed constraints")
            if self.reason is not None:
                raise ValueError("feasible candidate cannot have a blocking reason")
        elif not self.reason:
            raise ValueError("non-feasible candidate requires a reason")
        if not self.case_runs and (
            self.materialized_project_fingerprint is not None
            or any(value.value is not None for value in self.objectives)
            or any(
                item.metric_value.value is not None or item.met is not None
                for item in self.constraints
            )
        ):
            raise ValueError("candidate without runs cannot contain measured values")
        if len({run.case_id for run in self.case_runs}) != len(self.case_runs):
            raise ValueError("candidate case runs must have unique case IDs")
        return self


class OptimizationResult(CheckedRecord):
    schema_version: Literal[1] = 1
    result_id: Identifier
    problem_fingerprint: Sha256Digest
    problem_fingerprint_policy: Literal["sha256-f64-optimization-problem-v1"] = (
        "sha256-f64-optimization-problem-v1"
    )
    algorithm_id: Literal["exhaustive"] = "exhaustive"
    algorithm_version: Version = "1.0.0"
    candidates: tuple[CandidateResult, ...] = ()
    selected_candidate_id: Identifier | None = None
    pareto_candidate_ids: tuple[Identifier, ...] = ()
    combination_count: int = Field(ge=1, le=500)
    evaluated_count: int = Field(ge=0, le=500)
    completion_status: Literal["complete", "complete_unverified", "cancelled"]
    result_fingerprint: Sha256Digest
    result_fingerprint_policy: Literal["sha256-f64-optimization-result-v1"] = (
        "sha256-f64-optimization-result-v1"
    )
    artifact_hash_policy: Literal["sha256-json-artifact-v1"] = Field(
        default="sha256-json-artifact-v1", title="Checksum policy"
    )

    @model_validator(mode="after")
    def validate_selection(self) -> "OptimizationResult":
        ids = tuple(candidate.candidate_id for candidate in self.candidates)
        if len(ids) != len(set(ids)):
            raise ValueError("candidate IDs must be unique")
        if self.evaluated_count != len(self.candidates):
            raise ValueError("evaluated count must match candidate rows")
        if self.evaluated_count > self.combination_count:
            raise ValueError("evaluated count exceeds combination count")
        if len(set(self.pareto_candidate_ids)) != len(self.pareto_candidate_ids):
            raise ValueError("Pareto candidate IDs must be unique")
        selected_ids = set(self.pareto_candidate_ids)
        if self.selected_candidate_id is not None:
            selected_ids.add(self.selected_candidate_id)
        eligible_ids = {
            candidate.candidate_id
            for candidate in self.candidates
            if candidate.outcome == "feasible"
            and candidate.objectives
            and all(value.value is not None for value in candidate.objectives)
        }
        if not selected_ids.issubset(eligible_ids):
            raise ValueError("selected candidates must be feasible with objectives")
        if self.selected_candidate_id is not None and self.pareto_candidate_ids:
            raise ValueError("single selection and Pareto front cannot both be set")
        if self.completion_status in {"complete", "complete_unverified"}:
            if self.evaluated_count != self.combination_count:
                raise ValueError("complete study must evaluate every combination")
            if self.completion_status == "complete_unverified":
                if selected_ids:
                    raise ValueError("unverified study cannot select a design")
                if not any(
                    not candidate.case_runs
                    and candidate.outcome in {"invalid", "evaluation_failed"}
                    and any(
                        diagnostic.severity is Severity.ERROR
                        for diagnostic in candidate.diagnostics
                    )
                    for candidate in self.candidates
                ):
                    raise ValueError(
                        "unverified study requires a diagnosed failed choice"
                    )
        elif self.candidates or selected_ids:
            raise ValueError("cancelled study cannot seal partial candidates")
        return self


def validate_result_against_problem(
    problem: OptimizationProblem, result: OptimizationResult
) -> None:
    """Check links and objective shape; run values are verified by persistence."""
    OptimizationResult.model_validate(result.model_dump(mode="python"))
    if result.combination_count != problem.combination_count:
        raise ValueError("result combination count differs from problem")
    case_ids = {case.case_id for case in problem.required_cases}
    objective_metrics = tuple(objective.metric for objective in problem.objectives)
    constraint_specs = tuple(problem.constraints)
    for candidate in result.candidates:
        if tuple(value.metric for value in candidate.objectives) != objective_metrics:
            raise ValueError("candidate objective vector differs from problem")
        if tuple(item.constraint for item in candidate.constraints) != constraint_specs:
            raise ValueError("candidate constraints differ from problem")
        if not {run.case_id for run in candidate.case_runs}.issubset(case_ids):
            raise ValueError("candidate run references an unknown required case")
        if (
            candidate.outcome == "feasible"
            and {run.case_id for run in candidate.case_runs} != case_ids
        ):
            raise ValueError("feasible candidate lacks a required case run")
        if problem.mode == "generated_cable":
            _validate_generated_assignment(problem, candidate)
        else:
            _validate_authored_assignment(problem, candidate)
    assignments = tuple(
        tuple(choice.option_id for choice in candidate.assignment)
        for candidate in result.candidates
    )
    if len(set(assignments)) != len(assignments):
        raise ValueError("candidate assignments must be unique")
    feasible_count = sum(item.outcome == "feasible" for item in result.candidates)
    if result.completion_status == "cancelled":
        return
    if set(assignments) != _expected_assignments(problem):
        raise ValueError("complete result must cover every declared assignment")
    if result.completion_status == "complete_unverified":
        return
    if len(problem.objectives) == 1:
        if result.pareto_candidate_ids or bool(result.selected_candidate_id) != bool(
            feasible_count
        ):
            raise ValueError("single-objective selection does not match feasibility")
    elif result.selected_candidate_id is not None or bool(
        result.pareto_candidate_ids
    ) != bool(feasible_count):
        raise ValueError("Pareto selection does not match feasibility")


def _validate_generated_assignment(
    problem: OptimizationProblem, candidate: CandidateResult
) -> None:
    source = problem.source_project
    domain = problem.generated_cable
    assert source is not None and domain is not None
    if candidate.source_project_fingerprint != source.project_fingerprint:
        raise ValueError("candidate source project differs from generated input")
    if tuple(item.decision_id for item in candidate.assignment) != (
        "construction",
        "count",
    ):
        raise ValueError("generated assignment must choose construction and count")
    valid_ids = (
        {item.option_id for item in domain.construction_options},
        {item.option_id for item in domain.count_options},
    )
    if any(
        choice.option_id not in available
        for choice, available in zip(candidate.assignment, valid_ids, strict=True)
    ):
        raise ValueError("generated assignment contains an unknown option")


def _validate_authored_assignment(
    problem: OptimizationProblem, candidate: CandidateResult
) -> None:
    if (
        len(candidate.assignment) != 1
        or candidate.assignment[0].decision_id != "design"
    ):
        raise ValueError("authored assignment must choose one complete design")
    by_id = {option.option_id: option for option in problem.authored_designs}
    option = by_id.get(candidate.assignment[0].option_id)
    if option is None or (
        candidate.source_project_fingerprint != option.project.project_fingerprint
    ):
        raise ValueError("authored assignment does not match a pinned project")


def _expected_assignments(problem: OptimizationProblem) -> set[tuple[str, ...]]:
    if problem.mode == "authored":
        return {(option.option_id,) for option in problem.authored_designs}
    domain = problem.generated_cable
    assert domain is not None
    return set(
        product(
            (option.option_id for option in domain.construction_options),
            (option.option_id for option in domain.count_options),
        )
    )


def runless_failure_count(result: OptimizationResult) -> int:
    """Count choices whose recorded failure has no forward-run evidence."""
    return sum(
        not candidate.case_runs
        and candidate.outcome in {"invalid", "evaluation_failed"}
        for candidate in result.candidates
    )
