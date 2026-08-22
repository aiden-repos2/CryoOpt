"""Complete run-field projections, never new scientific calculations."""

from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import cast

from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.reporting.document import SECTION_TITLES, ReportFigure, ReportSection
from cryoopt.reporting.source_disclosure import inside_record, restricted_record_paths
from cryoopt.reporting.source_tables import field_table, named_fields, scalar_fields
from cryoopt.visualization.view_cells import (
    RUN_STATUS_FIELDS,
    source_statuses,
    view_source,
)
from cryoopt.visualization.view_types import ViewScalar, ViewSpec

_SCENARIO = "/input/calculation_scenario_snapshot"


def _configuration_fields(
    payload: Mapping[str, object],
    restricted_paths: tuple[str, ...],
) -> Iterable[tuple[str, ViewScalar]]:
    scenario = payload["input"]
    assert isinstance(scenario, Mapping)
    selected = scenario["calculation_scenario_snapshot"]
    for path, value in scalar_fields(selected, _SCENARIO):
        restricted_value = inside_record(path, restricted_paths) and path.rsplit(
            "/", 1
        )[-1] not in {
            "record_id",
            "record_version",
            "catalog_id",
        }
        if not restricted_value and "provenance" not in path.split("/"):
            yield path, value


def run_sections(run: AnalysisRun) -> dict[int, ReportSection]:
    source = view_source(run)
    payload = source.payload
    restricted_paths = restricted_record_paths(run)
    statuses = source_statuses(source, "/status", RUN_STATUS_FIELDS)
    prefix = run.input.scenario_id

    def table(
        suffix: str, title: str, fields: Iterable[tuple[str, ViewScalar]]
    ) -> ViewSpec:
        return field_table(
            f"run:{prefix}:{suffix}",
            title,
            run.checksum,
            fields,
            fingerprint=run.result_fingerprint,
        )

    def selected(suffix: str, title: str, names: tuple[str, ...]) -> ViewSpec:
        return table(suffix, title, named_fields(payload, names))

    def section(
        index: int, *tables: ViewSpec, notes: tuple[str, ...] = ()
    ) -> ReportSection:
        return ReportSection(
            str(index + 1),
            SECTION_TITLES[index],
            tables=tables,
            notes=notes,
            statuses=statuses,
        )

    input_payload = payload["input"]
    assert isinstance(input_payload, Mapping)
    project_snapshot = input_payload["source_project_snapshot"]
    assert isinstance(project_snapshot, Mapping)
    metadata = project_snapshot["metadata"]
    assert isinstance(metadata, Mapping)
    identity = (
        tuple(
            named_fields(
                payload,
                (
                    "run_id",
                    "created_at_utc",
                    "artifact_hash",
                    "artifact_hash_policy",
                    "result_fingerprint",
                    "result_fingerprint_policy",
                    "status",
                ),
            )
        )
        + tuple(
            (f"/input/{key}", cast(ViewScalar, value))
            for key, value in input_payload.items()
            if key
            in {
                "project_id",
                "scenario_id",
                "source_artifact_hash",
                "project_fingerprint",
                "project_fingerprint_policy",
                "input_fingerprint",
                "fingerprint_policy",
            }
        )
        + tuple(
            scalar_fields(
                metadata["title"], "/input/source_project_snapshot/metadata/title"
            )
        )
    )
    diagnostic_fields = tuple(scalar_fields(payload["diagnostics"], "/diagnostics"))
    assumption_fields = tuple(
        (path, value)
        for path, value in scalar_fields(payload["input"], "/input")
        if path.startswith(_SCENARIO + "/")
        and not inside_record(path, restricted_paths)
        and set(path.split("/"))
        & {
            "assumption_notes",
            "validity_conditions",
            "source_conditions",
            "held_constant_conditions",
            "origin_note",
            "source_note",
            "omissions",
            "thermalization_assumptions",
            "attenuation_conditions",
            "connector_notes",
        }
    )
    sections = {
        0: section(0, table("identity", f"Run {prefix}", identity)),
        1: section(
            1,
            selected("status", "Recorded run status", ("status",)),
            notes=(
                "Conceptual estimate, not certified refrigerator performance.",
                "Each status comes from the saved run.",
                "Missing values are left blank. The report uses the saved results.",
            ),
        ),
        2: section(
            2,
            table(
                "configuration",
                "Selected scenario inputs",
                _configuration_fields(payload, restricted_paths),
            ),
            notes=(
                "Only the selected scenario is included. "
                "The report includes numeric project inputs. Resolved catalog "
                "data and restricted records are excluded.",
            ),
        ),
        3: section(
            3,
            table("assumptions", "Authored conditions", assumption_fields),
            table("diagnostics", "Recorded diagnostics", diagnostic_fields),
            notes=(
                "Catalog-resolved or explicitly restricted record conditions are "
                "not copied here; record bindings and rights remain in section 11.",
            )
            if restricted_paths
            else (),
        ),
        4: section(
            4,
            selected("stages", "Stage budgets", ("stage_balances",)),
            selected("balance", "System balance and bottleneck", ("system_balance",)),
        ),
        5: section(
            5,
            selected(
                "ledger",
                "Complete contributions and ledger entries",
                ("contributions",),
            ),
        ),
        6: section(
            6,
            selected("cables", "Cable properties and availability", ("cable_results",)),
            notes=("An empty cable table means this run contains no cable results.",),
        ),
        9: section(
            9,
            selected(
                "versions",
                "Reproduction identifiers and software",
                (
                    "engine",
                    "numerical_policy",
                    "environment",
                    "evidence_snapshot",
                ),
            ),
        ),
    }
    if isinstance(run, AnalysisRunV2):
        study_payload = payload["study_results"]
        assert isinstance(study_payload, Mapping)
        fields = tuple(
            field
            for name, value in study_payload.items()
            if value is not None
            for field in scalar_fields(value, f"/study_results/{name}")
        )
        if fields:
            summary = sections[1]
            fit_note = (
                (
                    (
                        "A met predeclared held-out error threshold does not "
                        "qualify the entire hardware or engineering claim."
                    ),
                )
                if run.study_results.fit is not None
                else ()
            )
            sections[1] = replace(
                summary,
                tables=(
                    *summary.tables,
                    table("studies", "Study results", fields),
                ),
                notes=(
                    *summary.notes,
                    "Study states and criteria are separate from thermal status. "
                    "Unavailable values are not zero.",
                    *fit_note,
                ),
            )
    return sections


def reference_figures(run: AnalysisRun) -> tuple[ReportFigure, ...]:
    from cryoopt.visualization.run_views import run_views

    return tuple(
        ReportFigure(f"run:{run.input.scenario_id}:{view.view_id}", view)
        for view in run_views(run)
        if view.kind != "table"
    )


def merge_sections(
    parts: tuple[dict[int, ReportSection], ...],
) -> dict[int, ReportSection]:
    merged: dict[int, ReportSection] = {}
    for part in parts:
        for index, section in part.items():
            if index not in merged:
                merged[index] = section
            else:
                previous = merged[index]
                merged[index] = replace(
                    previous,
                    tables=previous.tables + section.tables,
                    figures=previous.figures + section.figures,
                    statuses=previous.statuses + section.statuses,
                    notes=tuple(dict.fromkeys(previous.notes + section.notes)),
                )
    return merged
