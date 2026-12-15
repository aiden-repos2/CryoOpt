"""Supplied capital prices remain comparable without complete annual costs."""

import csv
import io
import json
from copy import deepcopy
from typing import Any

import pytest

from cryoopt.application.compare_project import compare_project_execution_bytes
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.io.diff_csv import diff_csv_files
from cryoopt.io.diff_integrity import (
    diff_checksums_match,
    seal_scenario_diff,
)
from cryoopt.io.diff_json import (
    DiffJsonError,
    load_scenario_diff,
    scenario_diff_json,
)
from cryoopt.reporting import ReportPolicy, compose_diff_report
from cryoopt.visualization.diff_views import diff_views
from cryoopt.visualization.view_cells import pointer_value


def _document(reference: bytes, *, complete: bool = False) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(reference)
    document["schema_version"] = 2
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    document["model_policy"]["model_versions"]["SM-CST-001"] = "1.0.0"
    baseline = document["scenarios"][0]
    baseline["scenario_id"] = "baseline"
    baseline["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "workload-a",
        "kind": "nominal",
        "required_for_design": True,
        "required_stage_ids": ["stage-4k"],
    }
    cost: dict[str, Any] = {
        "currency": "USD",
        "price_year": 2026,
        "horizon_years": 5,
        "line_items": [_item("hardware", "capital", 100)],
    }
    if complete:
        cost.update(
            equipment_power={"value": 100, "unit": "W"},
            equipment_power_source="engineering_assumption",
            equipment_power_note="Supplied planning input",
            operating_hours_per_year=1000,
            tariff_per_kwh=0.1,
        )
        cost["line_items"].extend(
            (
                _item("service", "annual_maintenance", 5),
                _item("helium", "annual_helium_loss", 2),
            )
        )
    baseline["study"] = {"cost": cost}
    candidate = deepcopy(baseline)
    candidate["scenario_id"] = "candidate"
    candidate["study"]["cost"]["line_items"][0]["amount"] = 120
    document["scenarios"] = [baseline, candidate]
    return document


def _item(name: str, category: str, amount: float) -> dict[str, Any]:
    return {
        "item_id": name,
        "category": category,
        "amount": amount,
        "description": name,
        "source_kind": "engineering_assumption",
        "source_note": "Supplied planning input",
    }


def _compare(document: dict[str, Any]) -> ScenarioDiffV2:
    result = compare_project_execution_bytes(
        json.dumps(document).encode(), baseline_scenario_id="baseline"
    )
    assert isinstance(result, DiffExecution)
    assert isinstance(result.diff, ScenarioDiffV2)
    return result.diff


def test_capital_only_diff_save_reopen_csv_and_report(
    reference_bytes: bytes,
) -> None:
    diff = _compare(_document(reference_bytes))
    baseline, candidate = diff.costs
    assert baseline.capital_status == candidate.capital_status == "comparable"
    assert baseline.capital_delta == 0
    assert candidate.capital_delta == 20
    assert candidate.status == "result_unavailable"
    assert candidate.result is not None
    assert candidate.result.ownership_total is None
    assert candidate.ownership_delta is None
    reopened = load_scenario_diff(scenario_diff_json(diff))
    assert reopened == diff

    files = {item.name: item for item in diff_csv_files(reopened)}
    rows = list(
        csv.DictReader(io.StringIO(files["comparison_costs.csv"].data.decode()))
    )
    assert rows[1]["capital_status"] == "comparable"
    assert rows[1]["capital_delta"] == "20.0"
    assert rows[1]["ownership_total"] == rows[1]["ownership_delta"] == ""

    report = compose_diff_report(reopened, policy=ReportPolicy(include_figures=False))
    fields = {
        cell.source.path: cell.raw_value
        for section in report.sections
        for table in section.tables
        for row in table.rows
        for cell in row.cells
    }
    assert fields["/costs/1/capital_delta"] == 20
    assert fields["/costs/1/ownership_delta"] is None


def test_horizon_affects_only_ownership_comparability(
    reference_bytes: bytes,
) -> None:
    document = _document(reference_bytes, complete=True)
    document["scenarios"][1]["study"]["cost"]["horizon_years"] = 10
    candidate = _compare(document).costs[1]
    assert candidate.status == "horizon_mismatch"
    assert candidate.ownership_delta is None
    assert candidate.capital_status == "comparable"
    assert candidate.capital_delta == 20


@pytest.mark.parametrize("missing_cases", (False, True))
def test_price_difference_is_independent_of_operating_capability(
    reference_bytes: bytes, missing_cases: bool
) -> None:
    document = _document(reference_bytes, complete=True)
    if missing_cases:
        for scenario in document["scenarios"]:
            del scenario["operating_case"]
    else:
        document["scenarios"][0]["system"]["heat_sources"][0]["power"] = {
            "value": 0.005,
            "unit": "W",
        }
    candidate = _compare(document).costs[1]
    assert candidate.status == (
        "case_incomparable" if missing_cases else "capability_unmet"
    )
    assert candidate.ownership_delta is None
    assert candidate.capital_status == "comparable"
    assert candidate.capital_delta == 20


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    (
        ("currency", "EUR", "currency_mismatch"),
        ("price_year", 2025, "price_year_mismatch"),
        ("line_items", [], "capital_unavailable"),
    ),
)
def test_unknown_capital_and_mismatched_price_bases_withhold_difference(
    reference_bytes: bytes, field: str, value: object, expected: str
) -> None:
    document = _document(reference_bytes)
    document["scenarios"][1]["study"]["cost"][field] = value
    candidate = _compare(document).costs[1]
    assert candidate.capital_status == expected
    assert candidate.capital_delta is None


@pytest.mark.parametrize("missing_index", (0, 1))
def test_absent_cost_request_has_explicit_capital_status(
    reference_bytes: bytes, missing_index: int
) -> None:
    document = _document(reference_bytes)
    del document["scenarios"][missing_index]["study"]
    candidate = _compare(document).costs[1]
    assert candidate.capital_status == (
        "missing_baseline_cost" if missing_index == 0 else "missing_cost"
    )
    assert candidate.capital_delta is None


def test_explicit_zero_capital_is_known(reference_bytes: bytes) -> None:
    document = _document(reference_bytes)
    document["scenarios"][0]["study"]["cost"]["line_items"][0]["amount"] = 0
    candidate = _compare(document).costs[1]
    assert candidate.capital_status == "comparable"
    assert candidate.capital_delta == 120


def test_changed_mandatory_reserve_withholds_only_capability_diff(
    reference_bytes: bytes,
) -> None:
    document = _document(reference_bytes, complete=True)
    for scenario in document["scenarios"]:
        scenario["operating_case"]["required_study_constraints"] = ["reserve"]
    document["scenarios"][1]["analysis_settings"]["reserve_threshold"] = 0.25
    diff = _compare(document)
    assert diff.operating_cases[1].status == "requirements_mismatch"
    candidate = diff.costs[1]
    assert candidate.status == "case_incomparable"
    assert candidate.ownership_delta is None
    assert candidate.capital_status == "comparable"
    assert candidate.capital_delta == 20


def test_capital_projection_uses_its_own_saved_status(reference_bytes: bytes) -> None:
    diff = _compare(_document(reference_bytes))
    source = diff.model_dump(mode="json", exclude_none=False)
    view = next(item for item in diff_views(diff) if item.view_id == "diff-costs")
    for row in view.rows:
        for cell in row.cells:
            assert cell.raw_value == pointer_value(source, cell.source.path)
    row = view.rows[1]
    cells = {
        column.column_id: cell
        for column, cell in zip(view.columns, row.cells, strict=True)
    }
    assert cells["capital_delta"].raw_value == 20
    assert cells["capital_delta"].unit == "USD"
    assert cells["capital_delta"].statuses[0].value == "comparable"
    assert cells["ownership_delta"].statuses[0].value == "result_unavailable"
    assert "not equivalent capability" in " ".join(view.notices)


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("capital_status", "currency_mismatch"),
        ("capital_status", None),
        ("capital_delta", 1),
    ),
)
def test_inconsistent_saved_capital_diff_is_rejected(
    reference_bytes: bytes, field: str, value: object
) -> None:
    diff = _compare(_document(reference_bytes))
    payload = json.loads(scenario_diff_json(diff))
    payload["costs"][1][field] = value
    with pytest.raises(DiffJsonError) as caught:
        load_scenario_diff(json.dumps(payload).encode())
    assert caught.value.code == "COMPARISON_SCHEMA_INVALID"


def test_legacy_capital_diff_remains_unrecorded(
    reference_bytes: bytes,
) -> None:
    diff = _compare(_document(reference_bytes, complete=True))
    legacy = seal_scenario_diff(
        diff.model_copy(
            update={
                "costs": tuple(
                    row.model_copy(
                        update={"capital_status": None, "capital_delta": None}
                    )
                    for row in diff.costs
                )
            }
        )
    )
    data = scenario_diff_json(legacy)
    assert b'"capital_status"' not in data
    assert b'"capital_delta"' not in data
    reopened = load_scenario_diff(data)
    assert reopened == legacy
    assert diff_checksums_match(reopened)
    view = next(item for item in diff_views(reopened) if item.view_id == "diff-costs")
    cells = {
        column.column_id: cell
        for column, cell in zip(view.columns, view.rows[1].cells, strict=True)
    }
    assert cells["capital_status"].display_text == "Not recorded"
    assert cells["capital_delta"].raw_value is None
