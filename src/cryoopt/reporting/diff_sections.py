"""Check that the supplied runs match the scenario results in the report."""

from cryoopt.contracts.diff import RunOutcomeReference, ScenarioDiff
from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.contracts.run import AnalysisRun
from cryoopt.reporting.document import (
    SECTION_TITLES,
    ReportError,
    ReportFigure,
    ReportSection,
)
from cryoopt.reporting.source_tables import field_table, named_fields
from cryoopt.visualization.view_cells import source_statuses, view_source


def match_runs(diff: ScenarioDiff, runs: tuple[AnalysisRun, ...]) -> None:
    references = {
        item.scenario_id: item
        for item in diff.scenario_outcomes
        if isinstance(item, RunOutcomeReference)
    }
    if len({run.input.scenario_id for run in runs}) != len(runs):
        raise ReportError("REPORT_RUN_MISMATCH", "duplicate supplied scenario runs")
    for run in runs:
        expected = references.get(run.input.scenario_id)
        if expected is None or (
            expected.checksum != run.checksum
            or expected.run_id != run.run_id
            or expected.input_fingerprint != run.input.input_fingerprint
            or expected.result_fingerprint != run.result_fingerprint
            or expected.status != run.status
            or expected.basis.project_fingerprint != run.input.project_fingerprint
            or expected.basis.source_checksum != run.input.source_checksum
        ):
            raise ReportError(
                "REPORT_RUN_MISMATCH",
                "supplied run does not match the scenario diff reference",
            )


def diff_section(diff: ScenarioDiff) -> ReportSection:
    source = view_source(diff)
    fields: tuple[str, ...] = (
        "comparison_id",
        "artifact_hash",
        "comparison_fingerprint",
        "baseline_scenario_id",
        "comparison_status",
        "scenario_outcomes",
        "metrics",
        "diagnostics",
    )
    if isinstance(diff, ScenarioDiffV2):
        fields += ("operating_cases", "costs")
    table = field_table(
        "diff:record",
        "Baseline, outcomes and recorded deltas",
        diff.checksum,
        named_fields(source.payload, fields),
        fingerprint=diff.diff_fingerprint,
    )
    return ReportSection(
        "8",
        SECTION_TITLES[7],
        tables=(table,),
        statuses=source_statuses(source, "", ("comparison_status",)),
        notes=(
            "Values and delta eligibility are copied from this scenario diff; "
            "no baseline is inferred.",
        ),
    )


def diff_figures(
    diff: ScenarioDiff,
) -> tuple[ReportFigure, ...]:
    from cryoopt.visualization.diff_views import diff_views

    return tuple(
        ReportFigure(f"diff:{view.view_id}", view)
        for view in diff_views(diff)
        if view.kind != "table"
    )
