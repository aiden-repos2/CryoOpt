"""Check operating case differences in views, CSV files and reports."""

import csv
import io
import json
from copy import deepcopy

from cryoopt.application.compare_project import compare_project_execution_bytes
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.io.diff_csv import diff_csv_files
from cryoopt.reporting import ReportPolicy, compose_diff_report
from cryoopt.visualization.diff_views import diff_views
from cryoopt.visualization.view_cells import pointer_value


def _diff(reference_bytes: bytes, *, mismatched: bool) -> ScenarioDiffV2:
    document = json.loads(reference_bytes)
    document["schema_version"] = 2
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    document["model_policy"]["model_versions"]["SM-CST-001"] = "1.0.0"
    baseline = document["scenarios"][0]
    baseline.update(
        scenario_id="baseline",
        installation_id="install-a",
        operating_configuration_id="config-a",
        operating_state_id="state-a",
        operating_case={
            "case_id": "nominal",
            "workload_id": "workload-a",
            "kind": "nominal",
            "required_for_design": True,
            "required_stage_ids": ["stage-4k"],
        },
        study={
            "cost": {
                "currency": "USD",
                "price_year": 2026,
                "horizon_years": 5,
                "equipment_power": {"value": 100, "unit": "W"},
                "equipment_power_source": "engineering_assumption",
                "equipment_power_note": "Planning input",
                "operating_hours_per_year": 1000,
                "tariff_per_kwh": 0.1,
                "line_items": [
                    {
                        "item_id": name,
                        "category": category,
                        "amount": amount,
                        "description": name,
                        "source_kind": "engineering_assumption",
                        "source_note": "Planning input",
                    }
                    for name, category, amount in (
                        ("hardware", "capital", 100),
                        ("service", "annual_maintenance", 5),
                        ("helium", "annual_helium_loss", 2),
                    )
                ],
            }
        },
    )
    candidate = deepcopy(baseline)
    candidate["scenario_id"] = "candidate"
    candidate["operating_configuration_id"] = "config-b"
    candidate["operating_case"]["case_id"] = "adverse"
    candidate["operating_case"]["kind"] = "adverse"
    candidate["study"]["cost"]["line_items"][0]["amount"] = 120
    if mismatched:
        candidate["operating_case"]["workload_id"] = "workload-b"
    document["scenarios"] = [baseline, candidate]
    execution = compare_project_execution_bytes(
        json.dumps(document).encode(), baseline_scenario_id="baseline"
    )
    assert isinstance(execution, DiffExecution)
    assert isinstance(execution.diff, ScenarioDiffV2)
    return execution.diff


def test_comparable_case_and_cost_values_are_source_linked_everywhere(
    reference_bytes: bytes,
) -> None:
    diff = _diff(reference_bytes, mismatched=False)
    source = diff.model_dump(mode="json", exclude_none=False)
    views = {view.view_id: view for view in diff_views(diff)}
    assert {"diff-operating-cases", "diff-costs"} <= views.keys()
    for name in ("diff-operating-cases", "diff-costs"):
        view = views[name]
        assert view.kind == "table"
        for row in view.rows:
            for cell in row.cells:
                assert cell.source.checksum == diff.checksum
                assert cell.raw_value == pointer_value(source, cell.source.path)
    case = views["diff-operating-cases"].rows[1]
    costs = views["diff-costs"].rows[1]
    assert case.cells[-1].raw_value == 0
    assert costs.cells[-1].raw_value == 20
    assert costs.cells[-1].unit == "USD"

    report = compose_diff_report(diff, policy=ReportPolicy(include_figures=False))
    fields = {
        cell.source.path: cell.raw_value
        for table in report.sections[7].tables
        for row in table.rows
        for cell in row.cells
    }
    assert fields["/operating_cases/1/status"] == "comparable"
    assert fields["/operating_cases/1/smallest_margin_delta_w"] == 0
    assert fields["/costs/1/ownership_delta"] == 20


def test_incomparable_case_has_explicit_status_and_missing_deltas(
    reference_bytes: bytes,
) -> None:
    diff = _diff(reference_bytes, mismatched=True)
    views = {view.view_id: view for view in diff_views(diff)}
    case = views["diff-operating-cases"].rows[1]
    costs = views["diff-costs"].rows[1]
    assert case.cells[1].raw_value == "workload_mismatch"
    assert case.cells[-1].raw_value is None
    assert case.cells[-1].display_text == "Unavailable"
    assert costs.cells[1].raw_value == "case_incomparable"
    assert costs.cells[-2].raw_value is not None
    assert costs.cells[-1].raw_value is None

    files = {file.name: file for file in diff_csv_files(diff)}
    case_rows = list(
        csv.DictReader(
            io.StringIO(files["comparison_operating_cases.csv"].data.decode())
        )
    )
    cost_rows = list(
        csv.DictReader(io.StringIO(files["comparison_costs.csv"].data.decode()))
    )
    assert case_rows[1]["case_status"] == "workload_mismatch"
    assert case_rows[1]["smallest_margin_delta_w"] == ""
    assert cost_rows[1]["cost_status"] == "case_incomparable"
    assert cost_rows[1]["ownership_total"] != ""
    assert cost_rows[1]["ownership_delta"] == ""
