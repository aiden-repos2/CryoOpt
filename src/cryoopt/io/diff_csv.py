"""Write scenario values, deltas and diagnostics as CSV tables."""

import json
from collections.abc import Sequence

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.diff import (
    DiffMetricRow,
    ReportOutcomeReference,
    RunOutcomeReference,
    ScenarioDiff,
)
from cryoopt.contracts.diff_disclosure import (
    CAPACITY_CONDITION_CODE,
    CAPACITY_DERIVED_METRICS,
    capacity_condition_warning_targets,
)
from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.io.csv_encoding import (
    CsvFile,
    encode_csv,
    joined_cell,
    numeric_cell,
)
from cryoopt.io.diff_csv_bases import diff_bases_csv
from cryoopt.io.diff_csv_v2 import study_diff_csv_files


def diff_csv_files(diff: ScenarioDiff) -> tuple[CsvFile, ...]:
    files: tuple[CsvFile, ...] = (
        diff_bases_csv(diff),
        _summary(diff),
        _outcomes(diff),
        _metrics(diff),
        _diagnostics(diff),
    )
    if isinstance(diff, ScenarioDiffV2):
        files += study_diff_csv_files(diff)
    return tuple(sorted(files, key=lambda item: item.name))


def _summary(diff: ScenarioDiff) -> CsvFile:
    columns = (
        "comparison_schema_version",
        "comparison_id",
        "created_at_utc",
        "project_id",
        "source_artifact_hash",
        "project_fingerprint",
        "project_fingerprint_policy",
        "baseline_scenario_id",
        "comparison_status",
        "comparison_fingerprint",
        "comparison_fingerprint_policy",
        "artifact_hash",
        "artifact_hash_policy",
        "package_version",
        "build_id",
        "python_version",
        "platform",
        "locale",
        "dependencies",
    )
    row = (
        str(diff.comparison_schema_version),
        diff.diff_id,
        diff.created_at_utc.isoformat(),
        diff.project_id,
        diff.source_checksum,
        diff.project_fingerprint,
        diff.project_fingerprint_policy,
        diff.baseline_scenario_id,
        diff.status.value,
        diff.diff_fingerprint,
        diff.comparison_fingerprint_policy,
        diff.checksum,
        diff.artifact_hash_policy,
        diff.engine.package_version,
        diff.engine.build_id or "",
        diff.environment.python_version,
        diff.environment.platform,
        diff.environment.locale or "",
        joined_cell(diff.environment.dependencies),
    )
    return CsvFile("comparison_summary.csv", encode_csv(columns, (row,)))


def _outcomes(diff: ScenarioDiff) -> CsvFile:
    columns = (
        "comparison_id",
        "outcome_index",
        "scenario_id",
        "is_baseline",
        "outcome_type",
        "run_id",
        "report_id",
        "artifact_hash",
        "input_fingerprint",
        "result_fingerprint",
        "validation_status",
        "calculation_status",
        "applicability_status",
        "evidence_status",
        "feasibility_status",
        "stage_ids",
        "cable_statuses_json",
    )
    rows = tuple(
        _outcome_row(diff, index, item)
        for index, item in enumerate(diff.scenario_outcomes, start=1)
    )
    return CsvFile("comparison_outcomes.csv", encode_csv(columns, rows))


def _outcome_row(
    diff: ScenarioDiff,
    index: int,
    outcome: RunOutcomeReference | ReportOutcomeReference,
) -> tuple[str, ...]:
    common = (
        diff.diff_id,
        str(index),
        outcome.scenario_id,
        str(outcome.scenario_id == diff.baseline_scenario_id).lower(),
        outcome.outcome_type,
    )
    if isinstance(outcome, ReportOutcomeReference):
        return (
            *common,
            "",
            outcome.report_id,
            outcome.checksum,
            "",
            "",
            outcome.status.value,
            "",
            "",
            "",
            "",
            "",
            "",
        )
    return (
        *common,
        outcome.run_id,
        "",
        outcome.checksum,
        outcome.input_fingerprint,
        outcome.result_fingerprint,
        "",
        outcome.status.calculation_status.value,
        outcome.status.applicability_status.value,
        outcome.status.evidence_status.value,
        outcome.status.feasibility_status.value,
        joined_cell(outcome.stage_ids),
        _contracts(outcome.cable_statuses),
    )


def _metrics(diff: ScenarioDiff) -> CsvFile:
    columns = (
        "comparison_id",
        "metric_index",
        "cell_index",
        "scope",
        "target_id",
        "stage_id",
        "cable_id",
        "metric_id",
        "unit",
        "scenario_id",
        "is_baseline",
        "source_status",
        "source_value",
        "absolute_status",
        "absolute_delta",
        "relative_status",
        "relative_delta",
        "diagnostic_codes",
        "capacity_condition_warning_code",
    )
    condition_warnings = capacity_condition_warning_targets(diff)
    rows = tuple(
        _metric_cell(diff, metric_index, cell_index, metric, condition_warnings)
        for metric_index, metric in enumerate(diff.metrics, start=1)
        for cell_index, _ in enumerate(metric.cells, start=1)
    )
    return CsvFile("comparison_metrics.csv", encode_csv(columns, rows))


def _metric_cell(
    diff: ScenarioDiff,
    metric_index: int,
    cell_index: int,
    metric: DiffMetricRow,
    condition_warnings: frozenset[tuple[str, str]],
) -> tuple[str, ...]:
    cell = metric.cells[cell_index - 1]
    target_id = metric.stage_id or metric.cable_id
    assert target_id is not None
    return (
        diff.diff_id,
        str(metric_index),
        str(cell_index),
        metric.scope.value,
        target_id,
        metric.stage_id or "",
        metric.cable_id or "",
        metric.metric_id.value,
        metric.unit,
        cell.scenario_id,
        str(cell.scenario_id == diff.baseline_scenario_id).lower(),
        cell.source_status.value,
        numeric_cell(cell.source_value),
        cell.absolute_status.value,
        numeric_cell(cell.absolute_delta),
        cell.relative_status.value,
        numeric_cell(cell.relative_delta),
        joined_cell(cell.diagnostic_codes),
        (
            CAPACITY_CONDITION_CODE
            if metric.stage_id is not None
            and metric.metric_id in CAPACITY_DERIVED_METRICS
            and (cell.scenario_id, metric.stage_id) in condition_warnings
            else ""
        ),
    )


def _diagnostics(diff: ScenarioDiff) -> CsvFile:
    columns = (
        "comparison_id",
        "diagnostic_index",
        "code",
        "severity",
        "path",
        "object_id",
        "message",
        "context_json",
        "remedy",
        "caused_by",
    )
    rows = tuple(
        (
            diff.diff_id,
            str(index),
            item.code,
            item.severity.value,
            item.path,
            item.object_id or "",
            item.message,
            json.dumps(
                item.model_dump(mode="json")["context"],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
            item.remedy or "",
            item.caused_by or "",
        )
        for index, item in enumerate(diff.diagnostics, start=1)
    )
    return CsvFile("comparison_diagnostics.csv", encode_csv(columns, rows))


def _contracts(values: Sequence[FrozenContract]) -> str:
    payload = [item.model_dump(mode="json", exclude_none=True) for item in values]
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


__all__ = ["diff_csv_files"]
