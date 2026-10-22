"""Show saved scenario values and differences from the baseline."""

from cryoopt.contracts.diff import RunOutcomeReference, ScenarioDiff
from cryoopt.contracts.diff_disclosure import (
    CAPACITY_DERIVED_METRICS,
    capacity_condition_warning_targets,
)
from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.visualization.diff_v2_views import study_diff_views
from cryoopt.visualization.result_summary import diff_summary_views
from cryoopt.visualization.view_cells import source_cell, source_statuses, view_source
from cryoopt.visualization.view_types import TableColumn, ViewRow, ViewSpec


def diff_views(diff: ScenarioDiff) -> tuple[ViewSpec, ...]:
    source = view_source(diff)
    condition_warnings = capacity_condition_warning_targets(diff)
    outcome_rows = []
    for index, outcome in enumerate(diff.scenario_outcomes):
        base = f"/scenario_outcomes/{index}"
        is_run = isinstance(outcome, RunOutcomeReference)
        tags = source_statuses(
            source,
            f"{base}/status" if is_run else base,
            (
                "calculation_status",
                "applicability_status",
                "evidence_status",
                "feasibility_status",
            )
            if is_run
            else ("status",),
        )
        paths = (
            f"{base}/scenario_id",
            f"{base}/outcome_type",
            f"{base}/artifact_hash",
            f"{base}/status/calculation_status" if is_run else f"{base}/status",
            "/baseline_scenario_id",
        )
        outcome_rows.append(
            ViewRow(
                outcome.scenario_id,
                tuple(
                    source_cell(
                        source,
                        f"outcome:{outcome.scenario_id}:{name}",
                        path,
                        statuses=tags,
                    )
                    for name, path in zip(
                        ("scenario", "type", "document", "status", "baseline"),
                        paths,
                        strict=True,
                    )
                ),
            )
        )
    views = [
        ViewSpec(
            "diff-outcomes",
            "table",
            "Scenarios and baseline",
            diff.checksum,
            diff.diff_fingerprint,
            tuple(
                TableColumn(*item)
                for item in (
                    ("scenario_id", "Scenario"),
                    ("outcome_type", "Outcome type"),
                    ("artifact_hash", "Source document"),
                    ("status", "Outcome status"),
                    ("baseline_scenario_id", "Explicit baseline"),
                )
            ),
            tuple(outcome_rows),
            source_statuses(source, "", ("comparison_status",)),
            (
                "Unavailable scenarios remain listed even when there are "
                "no comparable metrics.",
            ),
        )
    ]
    for row_index, metric in enumerate(diff.metrics):
        base = f"/metrics/{row_index}"
        owner = metric.stage_id or metric.cable_id
        identity = f"diff:{metric.scope.value}:{owner}:{metric.metric_id.value}"
        rows = []
        for cell_index, cell in enumerate(metric.cells):
            cell_base = f"{base}/cells/{cell_index}"
            tags = source_statuses(
                source,
                cell_base,
                ("source_status", "absolute_status", "relative_status"),
            )
            row_id = f"{identity}:{cell.scenario_id}"
            rows.append(
                ViewRow(
                    row_id,
                    tuple(
                        source_cell(
                            source,
                            f"{row_id}:{name}",
                            f"{cell_base}/{name}",
                            unit=unit,
                            statuses=tags,
                            diagnostic_codes=cell.diagnostic_codes,
                        )
                        for name, unit in (
                            ("scenario_id", None),
                            ("source_value", metric.unit),
                            ("absolute_delta", metric.unit),
                            ("relative_delta", "1"),
                            ("source_status", None),
                            ("absolute_status", None),
                            ("relative_status", None),
                        )
                    ),
                )
            )
        affected_scenarios = tuple(
            sorted(
                scenario_id
                for scenario_id, stage_id in condition_warnings
                if stage_id == metric.stage_id
                and metric.metric_id in CAPACITY_DERIVED_METRICS
            )
        )
        condition_notice = (
            (
                "Capacity-source conditions differ from the baseline for "
                f"{', '.join(affected_scenarios)}. Deltas compare authored "
                "scenarios; source conditions are not normalized.",
            )
            if affected_scenarios
            else ()
        )
        views.append(
            ViewSpec(
                identity,
                "scenario_comparison",
                f"{owner} · {metric.metric_id.value}",
                diff.checksum,
                diff.diff_fingerprint,
                tuple(
                    TableColumn(*item)
                    for item in (
                        ("scenario_id", "Scenario"),
                        ("source_value", f"Value ({metric.unit})"),
                        ("absolute_delta", f"Absolute delta ({metric.unit})"),
                        ("relative_delta", "Relative delta (fraction)"),
                        ("source_status", "Value status"),
                        ("absolute_status", "Absolute status"),
                        ("relative_status", "Relative status"),
                    )
                ),
                tuple(rows),
                source_statuses(source, "", ("comparison_status",)),
                (
                    f"Baseline: {diff.baseline_scenario_id}",
                    "Values and deltas are copied from the saved scenario diff; "
                    "unavailable deltas are not zero.",
                    *condition_notice,
                ),
            )
        )
    if isinstance(diff, ScenarioDiffV2):
        views.extend(study_diff_views(diff, source))
    return (*diff_summary_views(diff), *views)


__all__ = ["diff_views"]
