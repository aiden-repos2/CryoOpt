"""Optimization tables and CSV retain exact saved values and run links."""

import csv
import io
import json

import pytest

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.diagnostics import Diagnostic, Severity
from cryoopt.contracts.optimization_problem import (
    AuthoredDesignOption,
    InputProjectRef,
    MetricTarget,
    OptimizationObjective,
    OptimizationProblem,
)
from cryoopt.contracts.optimization_result import (
    CandidateResult,
    CaseRunReference,
    MetricValue,
    OptimizationResult,
    OptionAssignment,
)
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.study_requests import OperatingCase
from cryoopt.io.optimization_csv import optimization_csv
from cryoopt.visualization.optimization_figure import render_pareto_figure
from cryoopt.visualization.optimization_views import optimization_views
from cryoopt.visualization.plotly_renderer import plotly_html
from cryoopt.visualization.plotly_traces import plot_traces
from cryoopt.visualization.view_cells import pointer_value

_DIGEST = "sha256:" + "a" * 64
_LOAD = MetricTarget(
    metric_id="stage_cooling_required_w", case_id="nominal", target_id="mxc"
)
_COST = MetricTarget(metric_id="ownership_total", case_id="nominal")
_MARGIN = MetricTarget(metric_id="smallest_stage_margin_w", case_id="nominal")


def _project_fingerprint(option_id: str) -> str:
    digit = {"alpha": "a", "bravo": "b", "charlie": "c"}[option_id]
    return "sha256:" + digit * 64


def _problem() -> OptimizationProblem:
    return OptimizationProblem(
        problem_id="tradeoff",
        mode="authored",
        authored_designs=tuple(
            AuthoredDesignOption(
                option_id=option,
                project=InputProjectRef(
                    project_id=f"project-{option}",
                    project_fingerprint=_project_fingerprint(option),
                ),
            )
            for option in ("alpha", "bravo", "charlie")
        ),
        required_cases=(
            OperatingCase(
                case_id="nominal",
                workload_id="workload",
                kind="nominal",
                required_for_design=True,
                required_stage_ids=("mxc",),
            ),
        ),
        objectives=(
            OptimizationObjective(metric=_LOAD, direction="min"),
            OptimizationObjective(metric=_COST, direction="min"),
        ),
    )


def _candidate(
    candidate_id: str,
    option_id: str,
    load: float,
    cost: float | None,
    outcome: str = "feasible",
) -> CandidateResult:
    return CandidateResult.model_validate(
        {
            "candidate_id": candidate_id,
            "assignment": (
                OptionAssignment(decision_id="design", option_id=option_id),
            ),
            "source_project_fingerprint": _project_fingerprint(option_id),
            "materialized_project_fingerprint": _DIGEST,
            "case_runs": (
                CaseRunReference(
                    case_id="nominal",
                    scenario_id="nominal",
                    run_id=f"run-{candidate_id}",
                    run_artifact_hash=_DIGEST,
                    run_result_fingerprint=_DIGEST,
                    overall_requirements_met=True,
                ),
            ),
            "objectives": (
                MetricValue(metric=_LOAD, value=load),
                MetricValue(
                    metric=_COST,
                    value=cost,
                    missing_reason="Cost not supplied" if cost is None else None,
                ),
            ),
            "outcome": outcome,
            "reason": None if outcome == "feasible" else "Cost not supplied",
        }
    )


def _result() -> OptimizationResult:
    return OptimizationResult(
        result_id="tradeoff-result",
        problem_fingerprint=_DIGEST,
        candidates=(
            _candidate("candidate-a", "alpha", 5, 9),
            _candidate("candidate-b", "bravo", 6, 7),
            _candidate("candidate-c", "charlie", 4, None, "unknown"),
        ),
        pareto_candidate_ids=("candidate-a", "candidate-b"),
        combination_count=3,
        evaluated_count=3,
        completion_status="complete",
        result_fingerprint=_DIGEST,
        artifact_hash=_DIGEST,
    )


def test_tables_point_to_exact_saved_candidate_and_run_fields() -> None:
    problem, result = _problem(), _result()
    candidate_table, pareto_table, run_table = optimization_views(problem, result)
    assert tuple(row.row_id for row in candidate_table.rows) == (
        "candidate-a",
        "candidate-b",
        "candidate-c",
    )
    assert tuple(row.row_id for row in pareto_table.rows) == (
        "candidate-a",
        "candidate-b",
    )
    assert len(run_table.rows) == 3
    assert all(
        view.source_checksum == result.checksum
        for view in (candidate_table, pareto_table, run_table)
    )
    payload = result.model_dump(mode="json", exclude_none=False)
    for view in (candidate_table, pareto_table, run_table):
        for row in view.rows:
            for cell in row.cells:
                assert cell.raw_value == pointer_value(payload, cell.source.path)
                assert cell.source.checksum == result.checksum


def test_csv_preserves_missing_cost_and_run_provenance() -> None:
    candidate_file, run_file = optimization_csv(_problem(), _result())
    rows = tuple(csv.DictReader(io.StringIO(candidate_file.data.decode())))
    runs = tuple(csv.DictReader(io.StringIO(run_file.data.decode())))
    assert len(rows) == 3
    assert rows[0]["objective_1_value"] == "5.0"
    assert rows[0]["objective_2_value"] == "9.0"
    assert rows[0]["objective_2_source_path"] == "/candidates/0/objectives/1/value"
    assert rows[2]["objective_2_value"] == ""
    assert rows[2]["objective_2_missing_reason"] == "Cost not supplied"
    assert rows[2]["is_solution"] == "false"
    assert runs[1]["run_id"] == "run-candidate-b"
    assert runs[1]["run_artifact_hash"] == _DIGEST
    assert runs[1]["source_path"] == "/candidates/1/case_runs/0"


def test_no_solution_tables_and_csv_are_explicitly_empty() -> None:
    problem = _problem()
    result = _result().model_copy(
        update={
            "candidates": tuple(
                candidate.model_copy(
                    update={"outcome": "infeasible", "reason": "Load bound"}
                )
                for candidate in _result().candidates
            ),
            "pareto_candidate_ids": (),
        }
    )
    candidates, solution, runs = optimization_views(problem, result)
    assert len(candidates.rows) == 3
    assert solution.rows == ()
    assert len(runs.rows) == 3
    candidate_file, _ = optimization_csv(problem, result)
    rows = tuple(csv.DictReader(io.StringIO(candidate_file.data.decode())))
    assert all(row["is_solution"] == "false" for row in rows)


def test_pareto_scatter_and_static_figure_use_recorded_two_axis_values() -> None:
    view = optimization_views(_problem(), _result())[1]
    trace = plot_traces(view, None)[0]
    assert trace["type"] == "scatter"
    assert trace["x"] == [5.0, 6.0]
    assert trace["y"] == [9.0, 7.0]
    assert "/candidates/0/objectives/0/value" in trace["customdata"][0]
    html = plotly_html(view)
    assert "optimization-pareto" in html
    assert "stage_cooling_required_w" in html
    svg = render_pareto_figure(view, "svg")
    png = render_pareto_figure(view, "png")
    assert svg.name == "optimization_pareto.svg"
    assert svg.data.startswith(b"<?xml")
    assert b"candidate-a" in svg.data
    assert png.data.startswith(b"\x89PNG\r\n\x1a\n")
    assert render_pareto_figure(view, "svg").data == svg.data


def test_three_objective_front_is_explicitly_a_two_axis_projection() -> None:
    problem = _problem().model_copy(
        update={
            "objectives": (
                *_problem().objectives,
                OptimizationObjective(metric=_MARGIN, direction="max"),
            )
        }
    )
    result = _result().model_copy(
        update={
            "candidates": tuple(
                candidate.model_copy(
                    update={
                        "objectives": (
                            *candidate.objectives,
                            MetricValue(metric=_MARGIN, value=3.0),
                        )
                    }
                )
                for candidate in _result().candidates
            )
        }
    )
    view = optimization_views(problem, result)[1]
    assert "objective 3" in " ".join(view.notices)
    trace = plot_traces(view, None)[0]
    assert "/candidates/0/objectives/2/value" in trace["customdata"][0]
    assert "objective 3" in render_pareto_figure(view, "svg").data.decode()


def _cost_run(reference_bytes: bytes, amount: float, price_year: int) -> AnalysisRunV2:
    document = json.loads(reference_bytes)
    document["schema_version"] = 2
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    document["model_policy"]["model_versions"]["SM-CST-001"] = "1.0.0"
    document["scenarios"][0]["study"] = {
        "cost": {
            "currency": "USD",
            "price_year": price_year,
            "horizon_years": 5,
            "equipment_power": {"value": 0, "unit": "W"},
            "equipment_power_source": "measured",
            "equipment_power_note": "Synthetic meter reading",
            "operating_hours_per_year": 0,
            "tariff_per_kwh": 0,
            "line_items": [
                {
                    "item_id": "capital",
                    "category": "capital",
                    "amount": amount,
                    "description": "Synthetic capital estimate",
                    "source_kind": "engineering_assumption",
                    "source_note": "Independent fixture",
                },
                {
                    "item_id": "maintenance",
                    "category": "annual_maintenance",
                    "amount": 0,
                    "description": "Synthetic maintenance",
                    "source_kind": "engineering_assumption",
                    "source_note": "Independent fixture",
                },
                {
                    "item_id": "helium",
                    "category": "annual_helium_loss",
                    "amount": 0,
                    "description": "Synthetic helium loss",
                    "source_kind": "engineering_assumption",
                    "source_note": "Independent fixture",
                },
            ],
        }
    }
    run = analyze_project_bytes(json.dumps(document).encode())
    assert isinstance(run, AnalysisRunV2)
    assert run.study_results.cost is not None
    assert run.study_results.cost.ownership_total == amount
    return run


def _result_with_runs(
    first: AnalysisRunV2, second: AnalysisRunV2
) -> OptimizationResult:
    replacements = []
    for candidate, run in zip(_result().candidates[:2], (first, second), strict=True):
        replacements.append(
            candidate.model_copy(
                update={
                    "case_runs": (
                        CaseRunReference(
                            case_id="nominal",
                            scenario_id=run.input.scenario_id,
                            run_id=run.run_id,
                            run_artifact_hash=run.checksum,
                            run_result_fingerprint=run.result_fingerprint,
                            overall_requirements_met=True,
                        ),
                    )
                }
            )
        )
    third = (
        _result()
        .candidates[2]
        .model_copy(
            update={
                "materialized_project_fingerprint": None,
                "case_runs": (),
                "objectives": (
                    MetricValue(metric=_LOAD, missing_reason="not evaluated"),
                    MetricValue(metric=_COST, missing_reason="not evaluated"),
                ),
                "outcome": "invalid",
                "reason": "not evaluated",
                "diagnostics": (
                    Diagnostic(
                        code="OPT_TEST_INVALID",
                        severity=Severity.ERROR,
                        message="not evaluated",
                    ),
                ),
            }
        )
    )
    return _result().model_copy(update={"candidates": (*replacements, third)})


def test_cost_basis_comes_from_verified_saved_runs(reference_bytes: bytes) -> None:
    first = _cost_run(reference_bytes, 9, 2026)
    second = _cost_run(reference_bytes, 7, 2026)
    result = _result_with_runs(first, second)
    runs = {first.run_id: first, second.run_id: second}
    candidates, pareto, _, basis_table = optimization_views(_problem(), result, runs)
    cost_cell = next(
        cell
        for cell in candidates.rows[0].cells
        if cell.cell_id.endswith("objective_1")
    )
    assert cost_cell.display_unit == "USD"
    assert "USD, 2026 price year, 5-year horizon" in " ".join(pareto.notices)
    assert basis_table.rows[0].cells[2].raw_value == "USD"
    assert basis_table.rows[0].cells[2].source.checksum == first.checksum
    candidate_file, _ = optimization_csv(_problem(), result, runs)
    rows = tuple(csv.DictReader(io.StringIO(candidate_file.data.decode())))
    assert rows[0]["objective_2_currency"] == "USD"
    assert rows[0]["objective_2_price_year"] == "2026"
    assert rows[0]["objective_2_horizon_years"] == "5.0"
    assert rows[0]["objective_2_basis_run_artifact_hash"] == first.checksum


def test_mismatched_saved_cost_basis_cannot_be_plotted_as_comparable(
    reference_bytes: bytes,
) -> None:
    first = _cost_run(reference_bytes, 9, 2026)
    second = _cost_run(reference_bytes, 7, 2027)
    result = _result_with_runs(first, second)
    runs = {first.run_id: first, second.run_id: second}
    with pytest.raises(ValueError, match="incomparable bases"):
        optimization_views(_problem(), result, runs)
