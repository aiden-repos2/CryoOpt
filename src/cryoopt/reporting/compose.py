"""Compose a report without recalculating the supplied results."""

from dataclasses import replace

from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.run import AnalysisRun
from cryoopt.reporting.diff_sections import (
    diff_figures,
    diff_section,
    match_runs,
)
from cryoopt.reporting.document import (
    SECTION_TITLES,
    ReportAuditEntry,
    ReportDocument,
    ReportPolicy,
    ReportSection,
    ReportSource,
)
from cryoopt.reporting.privacy import disclose_view
from cryoopt.reporting.provenance_sections import provenance_section
from cryoopt.reporting.run_sections import (
    merge_sections,
    reference_figures,
    run_sections,
)
from cryoopt.reporting.source_disclosure import restricted_record_paths
from cryoopt.reporting.source_tables import field_table, named_fields
from cryoopt.visualization.result_summary import (
    diff_summary_views,
    run_summary_views,
)
from cryoopt.visualization.temperature_display import temperature_display
from cryoopt.visualization.view_cells import source_statuses, view_source

_DEFAULT_POLICY = ReportPolicy()


def compose_report(
    run: AnalysisRun,
    *,
    diff: ScenarioDiff | None = None,
    policy: ReportPolicy = _DEFAULT_POLICY,
) -> ReportDocument:
    if diff is not None:
        match_runs(diff, (run,))
    return _compose((run,), diff, policy)


def compose_diff_report(
    diff: ScenarioDiff,
    *,
    runs: tuple[AnalysisRun, ...] = (),
    policy: ReportPolicy = _DEFAULT_POLICY,
) -> ReportDocument:
    match_runs(diff, runs)
    order = {
        item.scenario_id: index for index, item in enumerate(diff.scenario_outcomes)
    }
    ordered = tuple(sorted(runs, key=lambda run: order[run.input.scenario_id]))
    return _compose(ordered, diff, policy)


def _compose(
    runs: tuple[AnalysisRun, ...],
    diff: ScenarioDiff | None,
    policy: ReportPolicy,
) -> ReportDocument:
    parts = merge_sections(tuple(run_sections(run) for run in runs))
    sources = [
        ReportSource(run.checksum, "analysis_run", run.result_fingerprint)
        for run in runs
    ]
    figures = (
        tuple(figure for run in runs for figure in reference_figures(run))
        if policy.include_figures
        else ()
    )
    if diff is not None:
        sources.append(
            ReportSource(
                diff.checksum,
                "scenario_comparison",
                diff.diff_fingerprint,
            )
        )
        parts[7] = diff_section(diff)
        if policy.include_figures:
            figures += diff_figures(diff)
        if not runs:
            source = view_source(diff)
            statuses = source_statuses(source, "", ("comparison_status",))
            for index, keys in (
                (
                    0,
                    (
                        "comparison_id",
                        "created_at_utc",
                        "project_id",
                        "artifact_hash",
                        "comparison_fingerprint",
                        "project_fingerprint",
                        "comparison_status",
                    ),
                ),
                (1, ("comparison_status", "diagnostics")),
                (9, ("engine", "environment", "scenario_outcomes")),
            ):
                parts[index] = ReportSection(
                    str(index + 1),
                    SECTION_TITLES[index],
                    statuses=statuses,
                    tables=(
                        field_table(
                            f"diff:section-{index + 1}",
                            SECTION_TITLES[index],
                            diff.checksum,
                            named_fields(source.payload, keys),
                            fingerprint=diff.diff_fingerprint,
                        ),
                    ),
                )
    summaries = ((*diff_summary_views(diff),) if diff is not None else ()) + tuple(
        view for run in runs for view in run_summary_views(run)
    )
    first = parts[0]
    parts[0] = replace(first, tables=(*summaries, *first.tables))
    parts[8] = ReportSection(
        "9",
        SECTION_TITLES[8],
        figures=figures,
        notes=(
            "Figures use the same immutable presentation cells as interactive "
            "plots and tables, subject to the stated disclosure policy."
            if figures
            else "Reference figures were disabled by the report policy.",
        ),
    )
    parts[10] = provenance_section(runs)
    parts[11] = ReportSection(
        "12",
        SECTION_TITLES[11],
        notes=(
            "The appendix links each cell and status to its source "
            "hash and RFC6901 path.",
            "Pointers address model_dump(mode='json', exclude_none=False). "
            "Presentation labels are not scientific data.",
        ),
    )
    complete = []
    restricted = {run.checksum: restricted_record_paths(run) for run in runs}
    all_statuses = tuple(
        dict.fromkeys(
            status for section in parts.values() for status in section.statuses
        )
    )
    for index, title in enumerate(SECTION_TITLES):
        fallback = "The exact referenced AnalysisRun was not supplied for this section."
        if index == 7:
            fallback = "No scenario differences were supplied."
        section = parts.get(
            index, ReportSection(str(index + 1), title, notes=(fallback,))
        )
        if not section.statuses:
            section = replace(section, statuses=all_statuses)
        if index == 1:
            section = replace(
                section,
                notes=(
                    *section.notes,
                    "This report does not certify validation or scientific review.",
                    "Authored text is included by explicit policy."
                    if policy.include_authored_text
                    else "Authored prose is omitted by default, including private "
                    "notes and source descriptions. Review before sharing.",
                    "Disclosure filters cannot guarantee that arbitrary authored "
                    "identifiers contain no secrets.",
                    f"Temperature display: {policy.temperature_unit}. Numeric "
                    "display units may differ from separately listed authored-unit "
                    "fields; original source values and units remain in the audit.",
                    "Detailed configuration and ledgers describe only the explicitly "
                    "supplied runs. A scenario diff does not embed the other runs.",
                ),
            )
        complete.append(_disclose(section, policy, restricted))
    sections = tuple(complete)
    return ReportDocument(tuple(sources), sections, policy, audit=_audit(sections))


def _disclose(
    section: ReportSection,
    policy: ReportPolicy,
    restricted: dict[str, tuple[str, ...]],
) -> ReportSection:
    return replace(
        section,
        tables=tuple(
            temperature_display(disclose_view(table, policy), policy.temperature_unit)
            for table in section.tables
        ),
        figures=tuple(
            replace(
                item,
                view=temperature_display(
                    disclose_view(
                        item.view,
                        policy,
                        restricted_paths=restricted.get(item.view.source_checksum, ()),
                    ),
                    policy.temperature_unit,
                ),
            )
            for item in section.figures
        ),
        citations=tuple(
            replace(item, table=disclose_view(item.table, policy))
            for item in section.citations
        ),
    )


def _audit(sections: tuple[ReportSection, ...]) -> tuple[ReportAuditEntry, ...]:
    entries = {}
    for section in sections:
        for status in section.statuses:
            key = (f"section-{section.section_id}:{status.name}", status.source)
            entries[key] = ReportAuditEntry(*key)
        for view in (
            *section.tables,
            *(item.view for item in section.figures),
            *(item.table for item in section.citations),
        ):
            for status in view.statuses:
                key = (f"{view.view_id}:{status.name}", status.source)
                entries[key] = ReportAuditEntry(*key)
            for row in view.rows:
                for cell in row.cells:
                    entries[(cell.cell_id, cell.source)] = ReportAuditEntry(
                        cell.cell_id, cell.source
                    )
                    for status in cell.statuses:
                        key = (f"{cell.cell_id}:{status.name}", status.source)
                        entries[key] = ReportAuditEntry(*key)
        for citation in section.citations:
            for index, source in enumerate(citation.bindings):
                item = ReportAuditEntry(
                    f"{citation.citation_id}:binding-{index + 1}", source
                )
                entries[(item.item_id, source)] = item
    return tuple(entries.values())
