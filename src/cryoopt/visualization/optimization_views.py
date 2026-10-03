"""Source-linked tables projected from a sealed optimization result."""

from collections.abc import Iterable, Mapping
from typing import cast

from cryoopt.contracts.optimization_problem import OptimizationProblem
from cryoopt.contracts.optimization_result import (
    CandidateResult,
    OptimizationResult,
    runless_failure_count,
    validate_result_against_problem,
)
from cryoopt.contracts.optimization_saved_basis import (
    SavedCostBasis,
    saved_cost_bases,
)
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.immutable import deep_freeze
from cryoopt.json_types import JsonValue
from cryoopt.visualization.optimization_cost_views import (
    cost_basis_notice,
    cost_basis_table,
)
from cryoopt.visualization.view_cells import ViewSource, source_cell, source_statuses
from cryoopt.visualization.view_types import StatusTag, TableColumn, ViewRow, ViewSpec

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


def optimization_views(
    problem: OptimizationProblem,
    result: OptimizationResult,
    runs: Mapping[str, AnalysisRunV2] | None = None,
) -> tuple[ViewSpec, ...]:
    """Display recorded candidates and solutions without re-running models."""
    validate_result_against_problem(problem, result)
    bases = saved_cost_bases(problem, result, runs)
    source = ViewSource(
        result.checksum,
        cast(
            Mapping[str, JsonValue],
            deep_freeze(result.model_dump(mode="json", exclude_none=False)),
        ),
    )
    columns = _candidate_columns(problem)
    all_rows = _candidate_rows(
        problem, result, source, columns, range(len(result.candidates)), bases
    )
    runless_count = runless_failure_count(result)
    selection_withheld = result.completion_status == "complete_unverified"
    runless_notice = (
        (
            (
                f"{runless_count} choices have no linked forward run; their recorded "
                "failure reasons cannot be checked against a run."
            ),
        )
        if runless_count
        else ()
    )
    candidate_table = _table(
        result,
        "optimization-candidates",
        "Evaluated designs",
        columns,
        all_rows,
        (
            "Values are recorded in the saved result and linked to analysis runs; "
            "missing values are not zero.",
            *runless_notice,
        ),
    )
    selected = (
        (result.selected_candidate_id,)
        if result.selected_candidate_id is not None
        else result.pareto_candidate_ids
    )
    by_id = {
        candidate.candidate_id: index
        for index, candidate in enumerate(result.candidates)
    }
    solution_rows = _candidate_rows(
        problem, result, source, columns, (by_id[item] for item in selected), bases
    )
    solution_table = _table(
        result,
        "optimization-selected"
        if len(problem.objectives) == 1
        else "optimization-pareto",
        "Selected design" if len(problem.objectives) == 1 else "Pareto designs",
        columns,
        solution_rows,
        (
            (
                "Selection withheld: some choices could not be checked against a "
                "forward run. No winner or Pareto front is asserted."
                if selection_withheld
                else "Best among successfully evaluated, supplied choices; not a "
                "certified hardware recommendation."
            ),
            *runless_notice,
            *(
                ("Search was cancelled; no partial result was sealed.",)
                if result.completion_status == "cancelled"
                else ("No eligible design was found; inspect candidate outcomes.",)
                if not selected and not selection_withheld
                else ()
            ),
            *(
                (
                    "The two-axis plot shows objectives 1 and 2; frontier "
                    "membership also depends on objective 3.",
                )
                if len(problem.objectives) == 3
                else ()
            ),
            *cost_basis_notice(problem, result, bases),
        ),
        source_statuses(source, "", ("completion_status",)),
    )
    views: tuple[ViewSpec, ...] = (
        candidate_table,
        solution_table,
        _run_table(result, source),
    )
    if runs is not None and any(
        item.metric.metric_id == "ownership_total" for item in problem.objectives
    ):
        views += (cost_basis_table(result, source, bases),)
    return views


def _candidate_columns(problem: OptimizationProblem) -> tuple[TableColumn, ...]:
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


def _candidate_rows(
    problem: OptimizationProblem,
    result: OptimizationResult,
    source: ViewSource,
    columns: tuple[TableColumn, ...],
    indexes: Iterable[int],
    bases: Mapping[tuple[str, int], SavedCostBasis],
) -> tuple[ViewRow, ...]:
    rows = []
    for index in indexes:
        candidate = result.candidates[index]
        base = f"/candidates/{index}"
        paths = _candidate_paths(problem, candidate, base)
        tags = source_statuses(source, base, ("outcome",))
        rows.append(
            ViewRow(
                candidate.candidate_id,
                tuple(
                    source_cell(
                        source,
                        f"optimization:{candidate.candidate_id}:{column.column_id}",
                        paths[column.column_id],
                        unit=_column_unit(problem, candidate, column.column_id, bases),
                        statuses=tags,
                        missing_text="—"
                        if column.column_id.startswith("missing_reason_")
                        else "Unavailable",
                        diagnostic_codes=tuple(
                            item.code for item in candidate.diagnostics
                        ),
                    )
                    for column in columns
                ),
            )
        )
    return tuple(rows)


def _candidate_paths(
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


def _column_unit(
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


def _table(
    result: OptimizationResult,
    view_id: str,
    title: str,
    columns: tuple[TableColumn, ...],
    rows: tuple[ViewRow, ...],
    notices: tuple[str, ...],
    statuses: tuple[StatusTag, ...] = (),
) -> ViewSpec:
    return ViewSpec(
        view_id,
        "table",
        title,
        result.checksum,
        result.result_fingerprint,
        columns,
        rows,
        statuses=statuses,
        notices=notices,
    )


def _run_table(result: OptimizationResult, source: ViewSource) -> ViewSpec:
    fields = (
        ("candidate_id", "Candidate"),
        ("case_id", "Operating case"),
        ("scenario_id", "Scenario"),
        ("run_id", "Analysis run"),
        ("run_artifact_hash", "Run checksum"),
        ("run_result_fingerprint", "Run result fingerprint"),
        ("overall_requirements_met", "Requirements met"),
    )
    rows = []
    for candidate_index, candidate in enumerate(result.candidates):
        for run_index, run in enumerate(candidate.case_runs):
            base = f"/candidates/{candidate_index}/case_runs/{run_index}"
            paths = (
                f"/candidates/{candidate_index}/candidate_id",
                *(f"{base}/{key}" for key, _ in fields[1:]),
            )
            rows.append(
                ViewRow(
                    f"{candidate.candidate_id}:{run.case_id}",
                    tuple(
                        source_cell(
                            source,
                            f"optimization-run:{candidate.candidate_id}:{run.case_id}:{key}",
                            path,
                        )
                        for (key, _), path in zip(fields, paths, strict=True)
                    ),
                )
            )
    return _table(
        result,
        "optimization-runs",
        "Source analysis runs",
        tuple(TableColumn(*field) for field in fields),
        tuple(rows),
        ("Each candidate value is linked to its saved analysis run.",),
    )


__all__ = ["optimization_views"]
