"""Compact CSV projections of exact saved optimization candidates and run links."""

from collections.abc import Mapping

from cryoopt.contracts.optimization_problem import OptimizationProblem
from cryoopt.contracts.optimization_result import (
    OptimizationResult,
    validate_result_against_problem,
)
from cryoopt.contracts.optimization_saved_basis import saved_cost_bases
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.io.csv_encoding import CsvFile, encode_csv, joined_cell, numeric_cell


def optimization_csv(
    problem: OptimizationProblem,
    result: OptimizationResult,
    runs: Mapping[str, AnalysisRunV2] | None = None,
) -> tuple[CsvFile, CsvFile]:
    """Export candidate metrics and their source runs without recalculation."""
    validate_result_against_problem(problem, result)
    bases = saved_cost_bases(problem, result, runs)
    assignment_columns = (
        ("construction_option_id", "count_option_id")
        if problem.mode == "generated_cable"
        else ("design_option_id",)
    )
    columns = (
        "result_artifact_hash",
        "problem_id",
        "result_id",
        "study_status",
        "candidate_id",
        *assignment_columns,
        "outcome",
        "blocking_reason",
        "is_solution",
        "source_project_fingerprint",
        "materialized_project_fingerprint",
        "diagnostic_codes",
        *(
            column
            for index in range(len(problem.objectives))
            for column in (
                f"objective_{index + 1}_metric_id",
                f"objective_{index + 1}_case_id",
                f"objective_{index + 1}_target_id",
                f"objective_{index + 1}_direction",
                f"objective_{index + 1}_value",
                f"objective_{index + 1}_missing_reason",
                f"objective_{index + 1}_source_path",
                *(
                    (
                        f"objective_{index + 1}_currency",
                        f"objective_{index + 1}_price_year",
                        f"objective_{index + 1}_horizon_years",
                        f"objective_{index + 1}_basis_run_artifact_hash",
                        f"objective_{index + 1}_basis_source_path",
                    )
                    if problem.objectives[index].metric.metric_id == "ownership_total"
                    else ()
                ),
            )
        ),
        *(
            column
            for index in range(len(problem.constraints))
            for column in (
                f"constraint_{index + 1}_id",
                f"constraint_{index + 1}_met",
                f"constraint_{index + 1}_value",
            )
        ),
    )
    solutions = set(result.pareto_candidate_ids)
    if result.selected_candidate_id is not None:
        solutions.add(result.selected_candidate_id)
    rows = []
    for candidate_index, candidate in enumerate(result.candidates):
        metrics: list[str] = []
        for metric_index, objective in enumerate(problem.objectives):
            measured = (
                candidate.objectives[metric_index]
                if metric_index < len(candidate.objectives)
                else None
            )
            metrics.extend(
                (
                    objective.metric.metric_id,
                    objective.metric.case_id,
                    objective.metric.target_id or "",
                    objective.direction,
                    numeric_cell(measured.value) if measured else "",
                    (measured.missing_reason or "") if measured else "",
                    f"/candidates/{candidate_index}/objectives/{metric_index}/value"
                    if measured
                    else "",
                )
            )
            if objective.metric.metric_id == "ownership_total":
                basis = bases.get((candidate.candidate_id, metric_index))
                metrics.extend(
                    (
                        basis.cost.currency if basis else "",
                        str(basis.cost.price_year) if basis else "",
                        numeric_cell(basis.cost.horizon_years) if basis else "",
                        basis.run.checksum if basis else "",
                        "/study_results/cost" if basis else "",
                    )
                )
        constraints: list[str] = []
        for index, constraint in enumerate(problem.constraints):
            measured_constraint = (
                candidate.constraints[index]
                if index < len(candidate.constraints)
                else None
            )
            constraints.extend(
                (
                    constraint.constraint_id,
                    _boolean(measured_constraint.met) if measured_constraint else "",
                    numeric_cell(measured_constraint.metric_value.value)
                    if measured_constraint
                    else "",
                )
            )
        rows.append(
            (
                result.checksum,
                problem.problem_id,
                result.result_id,
                result.completion_status,
                candidate.candidate_id,
                *(item.option_id for item in candidate.assignment),
                candidate.outcome,
                candidate.reason or "",
                _boolean(candidate.candidate_id in solutions),
                candidate.source_project_fingerprint,
                candidate.materialized_project_fingerprint or "",
                joined_cell(tuple(item.code for item in candidate.diagnostics)),
                *metrics,
                *constraints,
            )
        )
    run_columns = (
        "result_artifact_hash",
        "candidate_id",
        "case_id",
        "scenario_id",
        "run_id",
        "run_artifact_hash",
        "run_result_fingerprint",
        "overall_requirements_met",
        "source_path",
    )
    run_rows = tuple(
        (
            result.checksum,
            candidate.candidate_id,
            run.case_id,
            run.scenario_id,
            run.run_id,
            run.run_artifact_hash,
            run.run_result_fingerprint,
            _boolean(run.overall_requirements_met),
            f"/candidates/{candidate_index}/case_runs/{run_index}",
        )
        for candidate_index, candidate in enumerate(result.candidates)
        for run_index, run in enumerate(candidate.case_runs)
    )
    return (
        CsvFile("optimization_candidates.csv", encode_csv(columns, tuple(rows))),
        CsvFile("optimization_case_runs.csv", encode_csv(run_columns, run_rows)),
    )


def _boolean(value: bool | None) -> str:
    return "" if value is None else str(value).lower()


__all__ = ["optimization_csv"]
