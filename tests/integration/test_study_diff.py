"""Only compare costs for compatible operating cases."""

import csv
import io
import json
from collections.abc import Callable
from copy import deepcopy
from typing import Any

import pytest

from cryoopt.application.compare_project import compare_project_execution_bytes
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.io.diff_csv import diff_csv_files
from cryoopt.io.diff_json import (
    DiffJsonError,
    load_scenario_diff,
    scenario_diff_json,
)


def _document(reference_bytes: bytes) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(reference_bytes)
    document["schema_version"] = 2
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    document["model_policy"]["model_versions"]["SM-CST-001"] = "1.0.0"
    baseline = document["scenarios"][0]
    baseline["scenario_id"] = "baseline"
    baseline["name"] = "Baseline"
    baseline["installation_id"] = "install-a"
    baseline["operating_configuration_id"] = "config-a"
    baseline["operating_state_id"] = "state-a"
    baseline["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "same-workload",
        "kind": "nominal",
        "required_for_design": True,
        "required_stage_ids": ["stage-4k"],
    }
    baseline["study"] = {"cost": _cost(100)}
    candidate = deepcopy(baseline)
    candidate["scenario_id"] = "candidate"
    candidate["name"] = "Candidate"
    candidate["operating_configuration_id"] = "config-b"
    candidate["operating_case"]["case_id"] = "adverse"
    candidate["operating_case"]["kind"] = "adverse"
    candidate["study"]["cost"]["line_items"][0]["amount"] = 120
    document["scenarios"] = [baseline, candidate]
    return document


def _cost(capital: float) -> dict[str, Any]:
    return {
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
                ("hardware", "capital", capital),
                ("service", "annual_maintenance", 5),
                ("helium", "annual_helium_loss", 2),
            )
        ],
    }


def _compare(document: dict[str, Any]) -> ScenarioDiffV2:
    result = compare_project_execution_bytes(
        json.dumps(document).encode(), baseline_scenario_id="baseline"
    )
    assert isinstance(result, DiffExecution)
    assert isinstance(result.diff, ScenarioDiffV2)
    return result.diff


def test_empty_case_cannot_claim_capability_matched_savings(
    reference_bytes: bytes,
) -> None:
    document = _document(reference_bytes)
    for scenario in document["scenarios"]:
        scenario["operating_case"]["required_stage_ids"] = []
    diff = _compare(document)
    assert diff.operating_cases[0].result is not None
    assert diff.operating_cases[0].result.overall_requirements_met is None
    assert diff.costs[1].status == "capability_unknown"
    assert diff.costs[1].ownership_delta is None


def test_comparable_nominal_and_adverse_cases_save_reopen_and_export(
    reference_bytes: bytes,
) -> None:
    diff = _compare(_document(reference_bytes))
    assert diff.comparison_schema_version == 2
    baseline, candidate = diff.operating_cases
    assert baseline.status == candidate.status == "comparable"
    assert candidate.case is not None and candidate.case.kind == "adverse"
    assert candidate.same_configuration is False
    assert candidate.smallest_margin_delta_w == 0
    assert diff.costs[1].status == "comparable"
    assert diff.costs[1].ownership_delta == 20

    reopened = load_scenario_diff(scenario_diff_json(diff))
    assert reopened == diff
    files = {item.name: item for item in diff_csv_files(reopened)}
    assert {"comparison_operating_cases.csv", "comparison_costs.csv"} <= set(files)
    case_rows = list(
        csv.DictReader(
            io.StringIO(files["comparison_operating_cases.csv"].data.decode())
        )
    )
    cost_rows = list(
        csv.DictReader(io.StringIO(files["comparison_costs.csv"].data.decode()))
    )
    assert case_rows[1]["same_configuration"] == "false"
    assert cost_rows[1]["ownership_delta"] == "20.0"


@pytest.mark.parametrize(
    ("change", "case_status", "cost_status"),
    (
        (
            lambda candidate: candidate["operating_case"].update(
                workload_id="less-work"
            ),
            "workload_mismatch",
            "case_incomparable",
        ),
        (
            lambda candidate: candidate["operating_case"].update(required_stage_ids=[]),
            "requirements_mismatch",
            "case_incomparable",
        ),
        (
            lambda candidate: candidate["study"]["cost"].update(currency="EUR"),
            "comparable",
            "currency_mismatch",
        ),
        (
            lambda candidate: candidate["study"]["cost"].update(price_year=2025),
            "comparable",
            "price_year_mismatch",
        ),
        (
            lambda candidate: candidate["study"]["cost"].update(horizon_years=10),
            "comparable",
            "horizon_mismatch",
        ),
    ),
)
def test_mismatched_bases_never_create_cost_savings(
    reference_bytes: bytes,
    change: Callable[[dict[str, Any]], object],
    case_status: str,
    cost_status: str,
) -> None:
    document = _document(reference_bytes)
    change(document["scenarios"][1])
    diff = _compare(document)
    assert diff.operating_cases[1].status == case_status
    assert diff.costs[1].status == cost_status
    assert diff.costs[1].ownership_delta is None


def test_changed_saved_cost_fails_integrity(reference_bytes: bytes) -> None:
    diff = _compare(_document(reference_bytes))
    payload = json.loads(scenario_diff_json(diff))
    payload["costs"][1]["result"]["ownership_total"] = 1
    with pytest.raises(DiffJsonError) as raised:
        load_scenario_diff(json.dumps(payload).encode())
    assert raised.value.code in {
        "COMPARISON_SCHEMA_INVALID",
        "COMPARISON_FINGERPRINT_MISMATCH",
    }


def test_cheaper_case_that_fails_a_required_limit_has_no_cost_delta(
    reference_bytes: bytes,
) -> None:
    document = _document(reference_bytes)
    candidate = document["scenarios"][1]
    candidate["study"]["cost"]["line_items"][0]["amount"] = 50
    candidate["system"]["heat_sources"][0]["power"] = {
        "value": 0.005,
        "unit": "W",
    }

    diff = _compare(document)

    assert diff.operating_cases[1].status == "comparable"
    assert diff.operating_cases[1].result is not None
    assert diff.operating_cases[1].result.overall_requirements_met is False
    assert diff.costs[1].status == "capability_unmet"
    assert diff.costs[1].ownership_delta is None


def test_unknown_required_channel_capacity_has_no_cost_delta(
    reference_bytes: bytes,
) -> None:
    document = _document(reference_bytes)
    for scenario in document["scenarios"]:
        scenario["operating_case"]["required_channels"] = [
            {"channel_kind": "readout", "count": 1}
        ]

    diff = _compare(document)

    assert diff.operating_cases[1].status == "comparable"
    assert diff.operating_cases[1].result is not None
    assert diff.operating_cases[1].result.overall_requirements_met is None
    assert diff.costs[1].status == "capability_unknown"
    assert diff.costs[1].ownership_delta is None
