"""Check the same study values in views, CSV and reports."""

import csv
import io
import json
from pathlib import Path
from typing import Any

import pytest

from cryoopt import analyze_project_bytes
from cryoopt.cli.app import main
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.io.run_csv import run_csv_files
from cryoopt.reporting import ReportPolicy, compose_report
from cryoopt.visualization.run_views import run_views
from cryoopt.visualization.view_cells import pointer_value


def _project(
    reference_bytes: bytes, model_id: str, study: dict[str, Any]
) -> dict[str, Any]:
    project: dict[str, Any] = json.loads(reference_bytes)
    project["schema_version"] = 2
    project["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    project["model_policy"]["model_versions"][model_id] = "1.0.0"
    project["scenarios"][0]["study"] = study
    return project


def _csv_rows(run: AnalysisRunV2) -> list[dict[str, str]]:
    file = next(item for item in run_csv_files(run) if item.name == "study_results.csv")
    return list(csv.DictReader(io.StringIO(file.data.decode())))


def test_partial_cost_is_visible_as_missing_in_views_csv_and_report(
    reference_bytes: bytes,
) -> None:
    project = _project(
        reference_bytes,
        "SM-CST-001",
        {"cost": {"currency": "USD", "price_year": 2026, "horizon_years": 5}},
    )
    run = analyze_project_bytes(json.dumps(project).encode())
    assert isinstance(run, AnalysisRunV2)

    view = next(item for item in run_views(run) if item.view_id == "study-cost")
    cells = {cell.source.path: cell for row in view.rows for cell in row.cells}
    missing = cells["/study_results/cost/ownership_total"]
    assert missing.raw_value is None
    assert missing.display_text == "Unavailable"
    assert cells["/study_results/cost/outcome/state"].raw_value == "unavailable"
    assert cells["/study_results/cost/annual_electricity"].raw_value is None
    assert cells["/study_results/cost/annual_electricity"].unit == "USD"
    assert cells["/study_results/cost/annual_maintenance"].raw_value is None
    assert cells["/study_results/cost/annual_helium"].raw_value is None
    assert cells["/study_results/cost/equipment_power_w"].raw_value is None
    assert cells["/study_results/cost/operating_hours_per_year"].raw_value is None
    assert cells["/study_results/cost/tariff_per_kwh"].unit == "USD/kWh"
    cost = run.study_results.cost
    assert cost is not None
    missing_view = next(
        item
        for item in run_views(run)
        if item.view_id == "study-cost-missing-categories"
    )
    assert tuple(row.cells[0].raw_value for row in missing_view.rows) == (
        cost.missing_categories
    )
    saved = run.model_dump(mode="json", exclude_none=False)
    assert pointer_value(saved, missing.source.path) is None

    rows = _csv_rows(run)
    ownership = next(
        item for item in rows if item["source_path"] == missing.source.path
    )
    assert ownership["value"] == ""
    assert ownership["value_status"] == "missing"
    assert ownership["study_state"] == "unavailable"
    assert ownership["unit"] == "USD"

    report = compose_report(run, policy=ReportPolicy(include_figures=False))
    study = next(
        item for item in report.sections[1].tables if "studies" in item.view_id
    )
    fields = {
        cell.source.path: cell.raw_value for row in study.rows for cell in row.cells
    }
    assert fields["/study_results/cost/ownership_total"] is None
    assert fields["/study_results/cost/outcome/state"] == "unavailable"


def test_fit_coefficients_and_authored_claim_reach_appropriate_outputs(
    reference_bytes: bytes,
) -> None:
    project = _project(reference_bytes, "SM-FIT-001", {})
    scenario = project["scenarios"][0]
    scenario.update(
        installation_id="fridge-a",
        operating_configuration_id="config-a",
        operating_state_id="state-a",
        study={
            "fit": {
                "dataset_id": "plate-data",
                "candidate_families": ["plate_isolated_50"],
                "criterion": {
                    "intended_use": "Private device measurement objective",
                    "metric": "rmse",
                    "tolerance": {"value": 0.001, "unit": "K"},
                    "declared_before_evaluation": True,
                    "source_note": "Synthetic criterion",
                },
            }
        },
    )
    project["response_datasets"] = [
        {
            "kind": "plate",
            "dataset_id": "plate-data",
            "dataset_version": "1.0.0",
            "installation_id": "fridge-a",
            "operating_configuration_id": "config-a",
            "operating_state_id": "state-a",
            "target_stage_id": "stage-4k",
            "load_reference": "applied_incremental",
            "load_zero_reference": "Heaters off with background load present",
            "temperature_unit": "K",
            "q50_unit": "W",
            "q4_unit": "W",
            "source_note": "Synthetic fit",
            "domain": {
                "q50_min": 0.0,
                "q50_max": 2.0,
                "q4_min": 0.0,
                "q4_max": 1.0,
            },
            "points": [
                {
                    "point_id": "a",
                    "role": "calibration",
                    "q50": 0.0,
                    "q4": 0.0,
                    "temperature": 4.0,
                },
                {
                    "point_id": "b",
                    "role": "calibration",
                    "q50": 2.0,
                    "q4": 1.0,
                    "temperature": 4.02,
                },
                {
                    "point_id": "held",
                    "role": "holdout",
                    "q50": 1.0,
                    "q4": 0.5,
                    "temperature": 4.01,
                },
            ],
        }
    ]
    run = analyze_project_bytes(json.dumps(project).encode())
    assert isinstance(run, AnalysisRunV2)
    assert run.study_results.fit is not None
    assert run.study_results.fit.predeclared_holdout_threshold_status == "met"
    views = run_views(run)
    summary = next(item for item in views if item.view_id == "study-fit")
    threshold = next(
        cell
        for row in summary.rows
        for cell in row.cells
        if cell.source.path == "/study_results/fit/predeclared_holdout_threshold_status"
    )
    assert threshold.raw_value == "met"
    assert any("does not qualify" in notice for notice in summary.notices)
    coefficient = next(
        item for item in views if item.view_id == "study-fit-coefficients-0"
    )
    assert any(
        cell.source.path.endswith("/coefficients/b")
        for row in coefficient.rows
        for cell in row.cells
    )
    rows = _csv_rows(run)
    slope = next(
        item for item in rows if item["source_path"].endswith("/coefficients/b")
    )
    assert slope["unit"] == "K/W"
    assert slope["value_status"] == "available"

    private = compose_report(run, policy=ReportPolicy(include_figures=False))
    public = compose_report(
        run,
        policy=ReportPolicy(include_figures=False, include_authored_text=True),
    )
    assert "Private device measurement objective" not in private.to_json()
    assert "Private device measurement objective" in public.to_json()
    public_fields = {
        cell.source.path: cell.raw_value
        for table in public.sections[1].tables
        for row in table.rows
        for cell in row.cells
    }
    assert (
        public_fields["/study_results/fit/predeclared_holdout_threshold_status"]
        == "met"
    )
    assert any("does not qualify" in note for note in public.sections[1].notes)


def test_v1_has_no_study_projection(reference_bytes: bytes) -> None:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    assert not isinstance(run, AnalysisRunV2)
    assert all(not item.view_id.startswith("study-") for item in run_views(run))
    assert all(item.name != "study_results.csv" for item in run_csv_files(run))
    report = compose_report(run, policy=ReportPolicy(include_figures=False))
    assert all("studies" not in item.view_id for item in report.sections[1].tables)


def test_operating_case_kind_and_overall_result_are_visible(
    reference_bytes: bytes,
) -> None:
    project = _project(
        reference_bytes,
        "SM-CST-001",
        {"cost": {"currency": "USD", "price_year": 2026, "horizon_years": 5}},
    )
    project["scenarios"][0]["operating_case"] = {
        "case_id": "adverse",
        "workload_id": "workload-a",
        "kind": "adverse",
        "required_for_design": True,
        "required_stage_ids": ["stage-4k"],
    }
    run = analyze_project_bytes(json.dumps(project).encode())
    assert isinstance(run, AnalysisRunV2)
    view = next(
        item for item in run_views(run) if item.view_id == "study-operating_case"
    )
    cells = {cell.source.path: cell for row in view.rows for cell in row.cells}
    assert cells["/study_results/operating_case/kind"].raw_value == "adverse"
    assert run.study_results.operating_case is not None
    assert (
        cells["/study_results/operating_case/overall_requirements_met"].raw_value
        == run.study_results.operating_case.overall_requirements_met
    )


def test_cli_analyze_and_export_keep_saved_study_results(
    reference_bytes: bytes, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = _project(
        reference_bytes,
        "SM-CST-001",
        {"cost": {"currency": "USD", "price_year": 2026, "horizon_years": 5}},
    )
    source = tmp_path / "project.json"
    document = tmp_path / "run.json"
    exported = tmp_path / "export"
    source.write_text(json.dumps(project))

    assert main(["analyze", str(source), "--output", str(document), "--compact"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["run_schema_version"] == 2
    assert output["study_results"]["cost"]["outcome"]["state"] == "unavailable"
    assert document.exists()

    assert main(["export", str(document), "--output", str(exported)]) == 0
    capsys.readouterr()
    with (exported / "study_results.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert any(
        row["source_path"] == "/study_results/cost/ownership_total"
        and row["value_status"] == "missing"
        for row in rows
    )
