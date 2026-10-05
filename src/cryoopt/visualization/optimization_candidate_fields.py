"""Column definitions, source paths, and units for optimization candidates."""

from collections.abc import Mapping

from cryoopt.contracts.optimization_problem import OptimizationProblem
from cryoopt.contracts.optimization_result import CandidateResult
from cryoopt.contracts.optimization_saved_basis import SavedCostBasis
from cryoopt.visualization.view_types import TableColumn

_UNITS = {
    "stage_cooling_required_w": "W",
    "stage_capacity_required_w": "W",
    "stage_margin_w": "W",
    "smallest_stage_margin_w": "W",
    "required_circulation_mol_s": "mol/s",
    "excited_population": "1",
    "readout_occupation": "1",
    "cable_mass_kg": "kg",
    "cable_delay_s": "s",
    "cable_attenuation_db": "dB",
}


def candidate_columns(problem: OptimizationProblem) -> tuple[TableColumn, ...]:
    assignment_columns = (
        (
            ("construction", "Cable construction"),
            ("count", "Cable count option"),
        )
        if problem.mode == "generated_cable"
        else (("design", "Design option"),)
    )
    return (
        TableColumn("candidate_id", "Candidate"),
        *(TableColumn(key, label) for key, label in assignment_columns),
        TableColumn("outcome", "Outcome"),
        TableColumn("reason", "Blocking reason"),
        *(
            TableColumn(
                f"objective_{index}", f"{item.metric.metric_id} ({item.direction})"
            )
            for index, item in enumerate(problem.objectives)
        ),
        *(
            TableColumn(f"missing_reason_{index}", f"Objective {index + 1} reason")
            for index in range(len(problem.objectives))
        ),
        TableColumn("source_project_fingerprint", "Source project fingerprint"),
        TableColumn(
            "materialized_project_fingerprint", "Candidate project fingerprint"
        ),
    )


def candidate_paths(
    problem: OptimizationProblem, candidate: CandidateResult, base: str
) -> dict[str, str]:
    paths = {
        "candidate_id": f"{base}/candidate_id",
        "outcome": f"{base}/outcome",
        "reason": f"{base}/reason",
        "source_project_fingerprint": f"{base}/source_project_fingerprint",
        "materialized_project_fingerprint": f"{base}/materialized_project_fingerprint",
    }
    for index, assignment in enumerate(candidate.assignment):
        paths[assignment.decision_id] = f"{base}/assignment/{index}/option_id"
    for index in range(len(problem.objectives)):
        paths[f"objective_{index}"] = f"{base}/objectives/{index}/value"
        paths[f"missing_reason_{index}"] = f"{base}/objectives/{index}/missing_reason"
    return paths


def column_unit(
    problem: OptimizationProblem,
    candidate: CandidateResult,
    column_id: str,
    bases: Mapping[tuple[str, int], SavedCostBasis],
) -> str | None:
    if not column_id.startswith("objective_"):
        return None
    index = int(column_id.removeprefix("objective_"))
    if problem.objectives[index].metric.metric_id == "ownership_total":
        basis = bases.get((candidate.candidate_id, index))
        return basis.cost.currency if basis is not None else None
    return _UNITS.get(problem.objectives[index].metric.metric_id)
