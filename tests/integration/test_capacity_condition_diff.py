"""Preserve cooling curve conditions when saving a scenario diff."""

import csv
import json
from copy import deepcopy
from io import StringIO

from cryoopt.analysis.diff_adapters import comparable_from_analysis_run
from cryoopt.analysis.scenario_diff import compare_named_scenarios
from cryoopt.application.compare_project import compare_project_execution_bytes
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.diff import DiffStatus, StageMetricId
from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.io.diff_csv import diff_csv_files
from cryoopt.io.diff_json import (
    load_scenario_diff,
    scenario_diff_json,
)
from cryoopt.io.run_json import analysis_run_json, load_analysis_run
from cryoopt.reporting import compose_diff_report
from cryoopt.visualization.diff_views import diff_views


def _document(reference_bytes: bytes, *, different: bool) -> bytes:
    document = json.loads(reference_bytes)
    candidate = deepcopy(document["scenarios"][0])
    candidate["scenario_id"] = "candidate"
    candidate["name"] = "Candidate"
    record = candidate["system"]["nodes"][1]["capacity"]["record"]
    record["capacity_model"]["capacity"]["value"] = 0.006
    if different:
        record["source_conditions"] = ["another documented source condition"]
        record["held_constant_conditions"] = ["different simultaneous load"]
    document["scenarios"].append(candidate)
    return json.dumps(document).encode()


def test_condition_difference_warns_in_sealed_json_and_export(
    reference_bytes: bytes,
) -> None:
    execution = compare_project_execution_bytes(
        _document(reference_bytes, different=True), baseline_scenario_id="baseline"
    )
    assert isinstance(execution, DiffExecution), execution.diagnostics
    diff = execution.diff

    assert diff.status is DiffStatus.COMPLETE
    warnings = [
        item
        for item in diff.diagnostics
        if item.code == "COMPARISON_CAPACITY_CONDITIONS_DIFFER"
    ]
    assert len(warnings) == 1
    assert warnings[0].context["differing_fields"] == [
        "source_conditions",
        "held_constant_conditions",
    ]
    capacity = next(
        row for row in diff.metrics if row.metric_id is StageMetricId.CAPACITY
    )
    candidate_cell = next(
        cell for cell in capacity.cells if cell.scenario_id == "candidate"
    )
    assert candidate_cell.absolute_delta == 0.001
    reopened = load_scenario_diff(scenario_diff_json(diff))
    assert reopened == diff
    restored_runs = tuple(
        load_analysis_run(analysis_run_json(run)) for run in execution.runs
    )
    recomputed = compare_named_scenarios(
        tuple(comparable_from_analysis_run(run) for run in restored_runs),
        baseline_scenario_id="baseline",
    )
    assert recomputed.diagnostics == diff.diagnostics
    diagnostics_csv = next(
        item.data
        for item in diff_csv_files(reopened)
        if item.name == "comparison_diagnostics.csv"
    )
    assert b"COMPARISON_CAPACITY_CONDITIONS_DIFFER" in diagnostics_csv
    metrics_csv = next(
        item.data
        for item in diff_csv_files(reopened)
        if item.name == "comparison_metrics.csv"
    )
    metric_rows = tuple(csv.DictReader(StringIO(metrics_csv.decode())))
    assert any(
        row["capacity_condition_warning_code"]
        == "COMPARISON_CAPACITY_CONDITIONS_DIFFER"
        for row in metric_rows
        if row["metric_id"] == StageMetricId.CAPACITY
        and row["scenario_id"] == "candidate"
    )
    assert all(
        not row["capacity_condition_warning_code"]
        for row in metric_rows
        if row["metric_id"] == StageMetricId.SIGNED_BALANCE
    )
    capacity_view = next(
        view for view in diff_views(reopened) if view.view_id.endswith(":capacity")
    )
    assert "source conditions are not normalized" in " ".join(capacity_view.notices)
    report = compose_diff_report(reopened, runs=execution.runs)
    assert "COMPARISON_CAPACITY_CONDITIONS_DIFFER" in report.to_json()
    assert any(
        "source conditions are not normalized" in notice
        for figure in report.sections[8].figures
        if figure.view.view_id.endswith(":capacity")
        for notice in figure.view.notices
    )


def test_matching_conditions_need_no_warning(reference_bytes: bytes) -> None:
    execution = compare_project_execution_bytes(
        _document(reference_bytes, different=False), baseline_scenario_id="baseline"
    )
    assert isinstance(execution, DiffExecution)
    assert execution.diff.status is DiffStatus.COMPLETE
    assert all(
        item.code != "COMPARISON_CAPACITY_CONDITIONS_DIFFER"
        for item in execution.diff.diagnostics
    )


def test_study_diff_retains_capacity_condition_caveat(
    reference_bytes: bytes,
) -> None:
    document = json.loads(_document(reference_bytes, different=True))
    document["schema_version"] = 2
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    for scenario in document["scenarios"]:
        scenario["installation_id"] = "installation-a"
        scenario["operating_configuration_id"] = "configuration-a"
        scenario["operating_state_id"] = "state-a"
        scenario["operating_case"] = {
            "case_id": "nominal",
            "workload_id": "workload-a",
            "kind": "nominal",
            "required_for_design": True,
            "required_stage_ids": ["stage-4k"],
        }

    execution = compare_project_execution_bytes(
        json.dumps(document).encode(), baseline_scenario_id="baseline"
    )

    assert isinstance(execution, DiffExecution), execution.diagnostics
    assert isinstance(execution.diff, ScenarioDiffV2)
    assert any(
        item.code == "COMPARISON_CAPACITY_CONDITIONS_DIFFER"
        for item in execution.diff.diagnostics
    )
    metric_csv = next(
        item.data
        for item in diff_csv_files(execution.diff)
        if item.name == "comparison_metrics.csv"
    )
    assert b"COMPARISON_CAPACITY_CONDITIONS_DIFFER" in metric_csv


def test_distinct_documented_configuration_remains_a_scenario_trade(
    reference_bytes: bytes,
) -> None:
    document = json.loads(_document(reference_bytes, different=True))
    capacity = document["scenarios"][1]["system"]["nodes"][1]["capacity"]
    capacity["operating_configuration_id"] = "alternate-configuration"
    capacity["record"]["baseline_configuration_id"] = "alternate-configuration"

    execution = compare_project_execution_bytes(
        json.dumps(document).encode(), baseline_scenario_id="baseline"
    )

    assert isinstance(execution, DiffExecution)
    assert execution.diff.status is DiffStatus.COMPLETE
    assert any(
        item.code == "COMPARISON_CAPACITY_CONDITIONS_DIFFER"
        for item in execution.diff.diagnostics
    )


def test_mismatched_selected_configuration_stays_screening_only(
    reference_bytes: bytes,
) -> None:
    document = json.loads(_document(reference_bytes, different=False))
    capacity = document["scenarios"][1]["system"]["nodes"][1]["capacity"]
    capacity["operating_configuration_id"] = "unsupported-configuration"

    execution = compare_project_execution_bytes(
        json.dumps(document).encode(), baseline_scenario_id="baseline"
    )

    assert isinstance(execution, DiffExecution)
    assert execution.diff.status is DiffStatus.INCOMPLETE
    assert any(
        item.code == "COMPARISON_OUTCOME_INELIGIBLE"
        for item in execution.diff.diagnostics
    )
    assert all(
        item.code != "COMPARISON_CAPACITY_CONDITIONS_DIFFER"
        for item in execution.diff.diagnostics
    )
