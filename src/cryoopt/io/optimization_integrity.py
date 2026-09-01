"""Canonical identities for immutable optimization problems and results."""

from cryoopt.contracts.optimization_problem import OptimizationProblem
from cryoopt.contracts.optimization_result import (
    OptimizationResult,
    validate_result_against_problem,
)
from cryoopt.fingerprint_encoding import canonical_json_fingerprint
from cryoopt.io.run_fingerprints import document_checksum


def optimization_problem_fingerprint(problem: OptimizationProblem) -> str:
    return canonical_json_fingerprint(
        problem.model_dump(mode="json", exclude_none=True)
    )


def optimization_result_fingerprint(result: OptimizationResult) -> str:
    payload = result.model_dump(
        mode="json",
        exclude_none=True,
        exclude={"result_id", "result_fingerprint", "artifact_hash"},
    )
    return canonical_json_fingerprint(payload)


def study_checksum(result: OptimizationResult) -> str:
    return document_checksum(result.model_dump(mode="json", exclude_none=True))


def seal_optimization_result(
    problem: OptimizationProblem, draft: OptimizationResult
) -> OptimizationResult:
    if draft.problem_fingerprint != optimization_problem_fingerprint(problem):
        raise ValueError("optimization result refers to a different problem")
    validate_result_against_problem(problem, draft)
    with_result = draft.model_copy(
        update={"result_fingerprint": optimization_result_fingerprint(draft)}
    )
    return with_result.model_copy(update={"artifact_hash": study_checksum(with_result)})


def verify_optimization_result(
    problem: OptimizationProblem, result: OptimizationResult
) -> None:
    if result.problem_fingerprint != optimization_problem_fingerprint(problem):
        raise ValueError("optimization problem fingerprint is inconsistent")
    validate_result_against_problem(problem, result)
    if result.result_fingerprint != optimization_result_fingerprint(result):
        raise ValueError("optimization result fingerprint is inconsistent")
    if result.checksum != study_checksum(result):
        raise ValueError("optimization file checksum is inconsistent")
