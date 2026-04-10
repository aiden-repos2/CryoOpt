import csv
import io
import json
from copy import deepcopy
from typing import Any, cast

from tests.unit._typed_fixture import variant_document
from tests.unit.io.diff_support import diff_fixture

from cryoopt.application.compare_project import compare_project_bytes
from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.io.csv_encoding import CsvFile
from cryoopt.io.diff_csv import diff_csv_files


def _files(diff: ScenarioDiff) -> dict[str, CsvFile]:
    return {item.name: item for item in diff_csv_files(diff)}


def _rows(file: CsvFile) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(file.data.decode("utf-8"))))


def _cable_diff(reference_bytes: bytes) -> ScenarioDiff:
    document = variant_document(reference_bytes)
    scenarios = cast(list[dict[str, Any]], document["scenarios"])
    candidate = deepcopy(scenarios[0])
    candidate["scenario_id"] = "candidate"
    candidate["name"] = "Candidate"
    scenarios.append(candidate)
    outcome = compare_project_bytes(
        json.dumps(document).encode(), baseline_scenario_id="baseline"
    )
    assert isinstance(outcome, ScenarioDiff)
    return outcome


def test_diff_csv_set_and_bytes_are_canonical() -> None:
    diff = diff_fixture()

    first = diff_csv_files(diff)
    second = diff_csv_files(diff)

    assert tuple(item.name for item in first) == (
        "comparison_diagnostics.csv",
        "comparison_metrics.csv",
        "comparison_outcomes.csv",
        "comparison_summary.csv",
    )
    assert first == second
    assert all(item.data.endswith(b"\n") for item in first)


def test_summary_and_diagnostics_preserve_document_identity() -> None:
    diff = diff_fixture()
    files = _files(diff)

    summary = _rows(files["comparison_summary.csv"])[0]
    diagnostic = _rows(files["comparison_diagnostics.csv"])[0]

    assert summary["comparison_id"] == diff.diff_id
    assert summary["comparison_schema_version"] == str(diff.comparison_schema_version)
    assert summary["created_at_utc"] == diff.created_at_utc.isoformat()
    assert summary["project_fingerprint"] == diff.project_fingerprint
    assert summary["comparison_status"] == diff.status.value
    assert summary["comparison_fingerprint"] == diff.diff_fingerprint
    assert summary["artifact_hash"] == diff.checksum
    assert summary["package_version"] == diff.engine.package_version
    assert summary["build_id"] == (diff.engine.build_id or "")
    assert summary["python_version"] == diff.environment.python_version
    assert summary["platform"] == diff.environment.platform
    assert summary["locale"] == (diff.environment.locale or "")
    assert summary["dependencies"] == ";".join(diff.environment.dependencies)
    assert diagnostic["diagnostic_index"] == "1"
    assert diagnostic["code"] == diff.diagnostics[0].code
    assert diagnostic["object_id"] == "candidate"
    assert json.loads(diagnostic["context_json"]) == {"stable_reason": "reference"}
    assert diagnostic["caused_by"] == "DIFF_SOURCE_NOTE"


def test_outcomes_keep_tagged_statuses_and_explicit_empty_cells() -> None:
    diff = diff_fixture(report_candidate=True)
    rows = _rows(_files(diff)["comparison_outcomes.csv"])

    baseline, candidate = rows
    assert [item["scenario_id"] for item in rows] == [
        item.scenario_id for item in diff.scenario_outcomes
    ]
    assert baseline["outcome_index"] == "1"
    assert baseline["is_baseline"] == "true"
    assert baseline["run_id"] == "run-baseline"
    assert baseline["report_id"] == ""
    assert baseline["validation_status"] == ""
    assert baseline["calculation_status"] == "complete"
    assert baseline["applicability_status"] == "applicable"
    assert baseline["evidence_status"] == "unreviewed"
    assert baseline["feasibility_status"] == "feasible"
    assert baseline["stage_ids"] == "stage-a"
    assert json.loads(baseline["cable_statuses_json"]) == []
    assert candidate["outcome_type"] == "validation_report"
    assert candidate["run_id"] == ""
    assert candidate["report_id"] == "report-candidate"
    assert candidate["validation_status"] == "resource_error"
    assert candidate["input_fingerprint"] == ""
    assert candidate["calculation_status"] == ""
    assert candidate["stage_ids"] == ""
    assert candidate["cable_statuses_json"] == ""


def test_metric_rows_follow_document_order_and_preserve_numeric_repr() -> None:
    diff = diff_fixture(report_candidate=True)
    rows = _rows(_files(diff)["comparison_metrics.csv"])
    expected = tuple(
        (metric_index, cell_index, metric, cell)
        for metric_index, metric in enumerate(diff.metrics, start=1)
        for cell_index, cell in enumerate(metric.cells, start=1)
    )

    assert len(rows) == len(expected)
    for row, (metric_index, cell_index, metric, cell) in zip(
        rows, expected, strict=True
    ):
        assert row["metric_index"] == str(metric_index)
        assert row["cell_index"] == str(cell_index)
        assert row["scope"] == metric.scope.value
        assert row["target_id"] == metric.stage_id
        assert row["metric_id"] == metric.metric_id.value
        assert row["unit"] == metric.unit
        assert row["scenario_id"] == cell.scenario_id
        assert row["source_status"] == cell.source_status.value
        assert row["source_value"] == (
            "" if cell.source_value is None else repr(cell.source_value)
        )
        assert row["absolute_delta"] == (
            "" if cell.absolute_delta is None else repr(cell.absolute_delta)
        )
        assert row["relative_delta"] == (
            "" if cell.relative_delta is None else repr(cell.relative_delta)
        )
        assert row["diagnostic_codes"] == ";".join(cell.diagnostic_codes)


def test_cable_metric_targets_are_projected_without_recalculation(
    reference_bytes: bytes,
) -> None:
    diff = _cable_diff(reference_bytes)
    rows = _rows(_files(diff)["comparison_metrics.csv"])
    cable_rows = [item for item in rows if item["scope"] == "cable"]

    assert cable_rows
    assert all(item["target_id"] == "cable-1" for item in cable_rows)
    assert all(item["stage_id"] == "" for item in cable_rows)
    assert all(item["cable_id"] == "cable-1" for item in cable_rows)
