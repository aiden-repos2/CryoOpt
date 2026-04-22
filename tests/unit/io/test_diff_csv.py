import csv
import io
import json
from copy import deepcopy
from typing import Any, cast

from tests.unit._typed_fixture import variant_document
from tests.unit.io.diff_support import diff_fixture

from cryoopt.application.compare_project import compare_project_bytes
from cryoopt.contracts.diff import (
    ReportOutcomeReference,
    RunOutcomeReference,
    ScenarioDiff,
)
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
        "comparison_bases.csv",
        "comparison_diagnostics.csv",
        "comparison_metrics.csv",
        "comparison_outcomes.csv",
        "comparison_summary.csv",
    )
    assert first == second
    assert all(item.data.endswith(b"\n") for item in first)


def test_basis_rows_reconcile_every_persisted_outcome_basis_field() -> None:
    diff = diff_fixture(report_candidate=True)
    rows = _rows(_files(diff)["comparison_bases.csv"])

    assert len(rows) == len(diff.scenario_outcomes)
    for index, (row, outcome) in enumerate(
        zip(rows, diff.scenario_outcomes, strict=True), start=1
    ):
        basis = outcome.basis
        assert row == {
            "comparison_id": diff.diff_id,
            "basis_index": str(index),
            "scenario_id": outcome.scenario_id,
            "is_baseline": str(
                outcome.scenario_id == diff.baseline_scenario_id
            ).lower(),
            "outcome_type": outcome.outcome_type,
            "project_id": basis.project_id,
            "source_artifact_hash": basis.source_checksum,
            "project_fingerprint": basis.project_fingerprint,
            "project_fingerprint_policy": basis.fingerprint_policy,
            "package_version": basis.engine.package_version,
            "build_id": basis.engine.build_id or "",
            "model_versions_json": json.dumps(
                [
                    item.model_dump(mode="json", exclude_none=True)
                    for item in basis.model_versions
                ],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
            "catalog_manifests_json": json.dumps(
                [
                    item.model_dump(mode="json", exclude_none=True)
                    for item in basis.catalog_manifests
                ],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
            "numerical_policy_id": basis.numerical_policy_id,
            "numerical_policy_version": str(basis.numerical_policy_version),
            "physical_constants_version": basis.physical_constants_version,
        }


def test_summary_and_diagnostics_preserve_document_identity() -> None:
    diff = diff_fixture()
    files = _files(diff)

    summary = _rows(files["comparison_summary.csv"])[0]
    diagnostic = _rows(files["comparison_diagnostics.csv"])[0]

    assert summary == {
        "comparison_schema_version": str(diff.comparison_schema_version),
        "comparison_id": diff.diff_id,
        "created_at_utc": diff.created_at_utc.isoformat(),
        "project_id": diff.project_id,
        "source_artifact_hash": diff.source_checksum,
        "project_fingerprint": diff.project_fingerprint,
        "project_fingerprint_policy": diff.project_fingerprint_policy,
        "baseline_scenario_id": diff.baseline_scenario_id,
        "comparison_status": diff.status.value,
        "comparison_fingerprint": diff.diff_fingerprint,
        "comparison_fingerprint_policy": diff.comparison_fingerprint_policy,
        "artifact_hash": diff.checksum,
        "artifact_hash_policy": diff.artifact_hash_policy,
        "package_version": diff.engine.package_version,
        "build_id": diff.engine.build_id or "",
        "python_version": diff.environment.python_version,
        "platform": diff.environment.platform,
        "locale": diff.environment.locale or "",
        "dependencies": ";".join(diff.environment.dependencies),
    }
    source = diff.diagnostics[0]
    assert diagnostic == {
        "comparison_id": diff.diff_id,
        "diagnostic_index": "1",
        "code": source.code,
        "severity": source.severity.value,
        "path": source.path,
        "object_id": source.object_id or "",
        "message": source.message,
        "context_json": json.dumps(
            source.model_dump(mode="json")["context"],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ),
        "remedy": source.remedy or "",
        "caused_by": source.caused_by or "",
    }


def test_outcomes_keep_tagged_statuses_and_explicit_empty_cells() -> None:
    diff = diff_fixture(report_candidate=True)
    rows = _rows(_files(diff)["comparison_outcomes.csv"])

    baseline, candidate = rows
    baseline_source, candidate_source = diff.scenario_outcomes
    assert isinstance(baseline_source, RunOutcomeReference)
    assert isinstance(candidate_source, ReportOutcomeReference)
    assert [item["scenario_id"] for item in rows] == [
        item.scenario_id for item in diff.scenario_outcomes
    ]
    assert baseline["comparison_id"] == diff.diff_id
    assert baseline["outcome_index"] == "1"
    assert baseline["is_baseline"] == "true"
    assert baseline["outcome_type"] == "analysis_run"
    assert baseline["run_id"] == "run-baseline"
    assert baseline["report_id"] == ""
    assert baseline["artifact_hash"] == baseline_source.checksum
    assert baseline["input_fingerprint"] == baseline_source.input_fingerprint
    assert baseline["result_fingerprint"] == baseline_source.result_fingerprint
    assert baseline["validation_status"] == ""
    assert baseline["calculation_status"] == "complete"
    assert baseline["applicability_status"] == "applicable"
    assert baseline["evidence_status"] == "unreviewed"
    assert baseline["feasibility_status"] == "feasible"
    assert baseline["stage_ids"] == "stage-a"
    assert json.loads(baseline["cable_statuses_json"]) == []
    assert candidate["comparison_id"] == diff.diff_id
    assert candidate["outcome_index"] == "2"
    assert candidate["is_baseline"] == "false"
    assert candidate["outcome_type"] == "validation_report"
    assert candidate["run_id"] == ""
    assert candidate["report_id"] == "report-candidate"
    assert candidate["artifact_hash"] == candidate_source.checksum
    assert candidate["validation_status"] == "resource_error"
    assert candidate["input_fingerprint"] == ""
    assert candidate["result_fingerprint"] == ""
    assert candidate["calculation_status"] == ""
    assert candidate["applicability_status"] == ""
    assert candidate["evidence_status"] == ""
    assert candidate["feasibility_status"] == ""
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
        assert row["comparison_id"] == diff.diff_id
        assert row["scope"] == metric.scope.value
        assert row["target_id"] == metric.stage_id
        assert row["stage_id"] == (metric.stage_id or "")
        assert row["cable_id"] == (metric.cable_id or "")
        assert row["metric_id"] == metric.metric_id.value
        assert row["unit"] == metric.unit
        assert row["scenario_id"] == cell.scenario_id
        assert (
            row["is_baseline"]
            == str(cell.scenario_id == diff.baseline_scenario_id).lower()
        )
        assert row["source_status"] == cell.source_status.value
        assert row["source_value"] == (
            "" if cell.source_value is None else repr(cell.source_value)
        )
        assert row["absolute_delta"] == (
            "" if cell.absolute_delta is None else repr(cell.absolute_delta)
        )
        assert row["absolute_status"] == cell.absolute_status.value
        assert row["relative_delta"] == (
            "" if cell.relative_delta is None else repr(cell.relative_delta)
        )
        assert row["relative_status"] == cell.relative_status.value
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
