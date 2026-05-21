"""Source bindings and rights metadata, without embedding record payloads."""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace

from cryoopt.contracts.run import AnalysisRun
from cryoopt.reporting.document import SECTION_TITLES, ReportCitation, ReportSection
from cryoopt.reporting.source_tables import field_table, scalar_fields
from cryoopt.visualization.view_cells import (
    RUN_STATUS_FIELDS,
    source_statuses,
    view_source,
)
from cryoopt.visualization.view_types import SourceRef, StatusTag, ViewScalar


def _provenance_nodes(
    value: object, path: str
) -> Iterable[tuple[str, Mapping[str, object]]]:
    if isinstance(value, Mapping):
        for key, child in value.items():
            segment = str(key).replace("~", "~0").replace("/", "~1")
            pointer = f"{path}/{segment}"
            if key == "provenance" and isinstance(child, Mapping):
                yield pointer, child
            elif key not in {"extensions", "context", "display_preferences"}:
                yield from _provenance_nodes(child, pointer)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for index, child in enumerate(value):
            yield from _provenance_nodes(child, f"{path}/{index}")


def _record_identities(value: object, path: str) -> Iterable[tuple[str, ViewScalar]]:
    if isinstance(value, Mapping):
        if value.get("source_kind") in {"inline", "catalog"}:
            for key in ("source_kind", "catalog_id", "record_id", "record_version"):
                if key in value:
                    yield from scalar_fields(value[key], f"{path}/{key}")
        for key, child in value.items():
            if key not in {"extensions", "context", "display_preferences"}:
                yield from _record_identities(child, f"{path}/{key}")
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for index, child in enumerate(value):
            yield from _record_identities(child, f"{path}/{index}")


def provenance_section(runs: tuple[AnalysisRun, ...]) -> ReportSection:
    tables = []
    citations: dict[str, ReportCitation] = {}
    statuses: list[StatusTag] = []
    for run in runs:
        source = view_source(run)
        statuses.extend(source_statuses(source, "/status", RUN_STATUS_FIELDS))
        fields: list[tuple[str, ViewScalar]] = []
        for path, value in scalar_fields(
            source.payload["catalog_snapshot"], "/catalog_snapshot"
        ):
            if "record_snapshot" not in path.split("/"):
                fields.append((path, value))
        fields.extend(
            scalar_fields(source.payload["evidence_snapshot"], "/evidence_snapshot")
        )
        selected = source.payload["input"]
        assert isinstance(selected, Mapping)
        roots = (
            (
                "/input/calculation_scenario_snapshot",
                selected["calculation_scenario_snapshot"],
            ),
            ("/catalog_snapshot", source.payload["catalog_snapshot"]),
        )
        for base, root_value in roots:
            fields.extend(_record_identities(root_value, base))
            for path, provenance in _provenance_nodes(root_value, base):
                for key, item in provenance.items():
                    if key != "citations":
                        fields.extend(scalar_fields(item, f"{path}/{key}"))
                source_citations = provenance.get("citations", ())
                assert isinstance(source_citations, Sequence)
                for index, citation in enumerate(source_citations):
                    pointer = f"{path}/citations/{index}"
                    citation_fields = tuple(scalar_fields(citation, pointer))
                    key = json.dumps(
                        [(p.removeprefix(pointer), v) for p, v in citation_fields],
                        sort_keys=True,
                    )
                    binding = SourceRef(run.checksum, pointer)
                    if key in citations:
                        existing = citations[key]
                        citations[key] = replace(
                            existing, bindings=(*existing.bindings, binding)
                        )
                    else:
                        citation_id = f"citation-{len(citations) + 1}"
                        citations[key] = ReportCitation(
                            citation_id,
                            field_table(
                                citation_id,
                                citation_id,
                                run.checksum,
                                citation_fields,
                                fingerprint=run.result_fingerprint,
                            ),
                            (binding,),
                        )
        tables.append(
            field_table(
                f"run:{run.input.scenario_id}:provenance",
                "Record pins, evidence and rights",
                run.checksum,
                fields,
                fingerprint=run.result_fingerprint,
            )
        )
    return ReportSection(
        "11",
        SECTION_TITLES[10],
        tables=tuple(tables),
        citations=tuple(citations.values()),
        statuses=tuple(statuses),
        notes=(
            "No exact runs were supplied; detailed record provenance is unavailable."
            if not runs
            else "Provenance below belongs to the explicitly supplied runs.",
            "Only embedded provenance metadata is reported. "
            "No source files or raw catalog records are attached.",
            "Repeated citations share one entry; all original record bindings "
            "remain in the source audit.",
            "Missing rights or attribution do not permit source redistribution.",
        ),
    )
