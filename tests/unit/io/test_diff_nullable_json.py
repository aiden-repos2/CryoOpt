"""Preserve required null values when reopening a scenario diff."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from cryoopt import compare_project_execution_bytes
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.contracts.diff import DeltaStatus, DiffStatus, StageMetricId
from cryoopt.io.diff_integrity import diff_checksums_match
from cryoopt.io.diff_json import (
    DiffJsonError,
    load_scenario_diff,
    read_diff_bytes,
    scenario_diff_json,
    write_scenario_diff,
)


def _execution(reference: bytes, case: str) -> DiffExecution:
    project = json.loads(reference)
    if case == "incompatible":
        path = Path(__file__).parents[3] / "examples/golden/gld_010/project.json"
        result = compare_project_execution_bytes(
            path.read_bytes(), baseline_scenario_id="total-a-reference"
        )
    else:
        candidate = deepcopy(project["scenarios"][0])
        candidate["scenario_id"] = "candidate"
        project["scenarios"].append(candidate)
        if case == "zero_baseline":
            for scenario in project["scenarios"]:
                scenario["system"]["nodes"][1]["capacity"]["record"]["capacity_model"][
                    "capacity"
                ]["value"] = 0.004
            candidate["system"]["heat_sources"][0]["power"]["value"] = 0.002
        else:
            project["catalog_manifests"] = [
                {
                    "catalog_id": "missing-test-catalog",
                    "catalog_version": "1.0.0",
                    "content_hash": "sha256:" + "0" * 64,
                    "source_kind": "bundled",
                    "expected_evidence_status": "unreviewed",
                    "expected_licensing_status": "user_supplied",
                }
            ]
            candidate["system"]["thermal_paths"][0]["material"] = {
                "source_kind": "catalog",
                "catalog_id": "missing-test-catalog",
                "record_id": "missing-record",
                "record_version": "1.0.0",
            }
        result = compare_project_execution_bytes(
            json.dumps(project).encode(), baseline_scenario_id="baseline"
        )
    assert isinstance(result, DiffExecution)
    return result


@pytest.mark.parametrize("case", ("resource_error", "zero_baseline", "incompatible"))
@pytest.mark.parametrize("indent", (2, None))
def test_real_outcome_json_and_atomic_round_trips(
    reference_bytes: bytes, tmp_path: Path, case: str, indent: int | None
) -> None:
    execution = _execution(reference_bytes, case)
    diff = execution.diff
    before = diff.model_dump_json()
    if case == "resource_error":
        assert execution.validation_reports[0].status.value == "resource_error"
        assert diff.status is DiffStatus.INCOMPLETE
        assert all(row.cells[1].source_value is None for row in diff.metrics)
    elif case == "zero_baseline":
        row = next(
            item for item in diff.metrics if item.metric_id == StageMetricId.MARGIN
        )
        assert row.cells[0].source_value == 0.0
        assert row.cells[1].absolute_delta != 0.0
        assert all(cell.relative_delta is None for cell in row.cells)
        assert all(
            cell.relative_status == DeltaStatus.RELATIVE_UNDEFINED for cell in row.cells
        )
    else:
        assert diff.status is DiffStatus.FAILED
        assert not diff.metrics
        assert {item.code for item in diff.diagnostics} == {
            "COMPARISON_INCOMPATIBLE_RUN"
        }

    data = scenario_diff_json(diff, indent=indent)
    loaded = load_scenario_diff(data)
    assert loaded == diff
    assert diff_checksums_match(loaded)
    assert loaded.comparison_schema_version == 1
    assert diff.model_dump_json() == before
    for row in json.loads(data)["metrics"]:
        for cell in row["cells"]:
            assert {"source_value", "absolute_delta", "relative_delta"} <= cell.keys()
    destination = tmp_path / "nested" / "diff.json"
    write_scenario_diff(destination, diff)
    assert load_scenario_diff(read_diff_bytes(destination)) == diff


def test_missing_required_null_is_still_a_schema_error(reference_bytes: bytes) -> None:
    diff = _execution(reference_bytes, "resource_error").diff
    payload = json.loads(scenario_diff_json(diff))
    del payload["metrics"][0]["cells"][1]["source_value"]
    with pytest.raises(DiffJsonError) as caught:
        load_scenario_diff(json.dumps(payload).encode())
    assert caught.value.code == "COMPARISON_SCHEMA_INVALID"
