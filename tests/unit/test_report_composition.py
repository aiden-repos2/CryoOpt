"""Exact report-source reconciliation and explicit privacy policy."""

import json
from collections.abc import Iterable
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from typing import Any

import pytest

from cryoopt import analyze_project_bytes, compare_project_execution_bytes
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.contracts.run import AnalysisRun
from cryoopt.reporting import (
    ReportDocument,
    ReportError,
    ReportPolicy,
    compose_diff_report,
    compose_report,
)
from cryoopt.reporting.document import SECTION_TITLES
from cryoopt.visualization.view_cells import pointer_value
from cryoopt.visualization.view_types import DisplayCell


def report_cells(document: ReportDocument) -> Iterable[DisplayCell]:
    for section in document.sections:
        for table in (
            *section.tables,
            *(item.view for item in section.figures),
            *(item.table for item in section.citations),
        ):
            for row in table.rows:
                yield from row.cells


@pytest.fixture
def report_run(reference_bytes: bytes) -> AnalysisRun:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    return run


def test_report_sections_reconcile_and_are_immutable(report_run: AnalysisRun) -> None:
    before = report_run.model_dump_json()
    document = compose_report(report_run)
    assert tuple(section.title for section in document.sections) == SECTION_TITLES
    assert len(document.audit) > 200
    source = report_run.model_dump(mode="json", exclude_none=False)
    for cell in report_cells(document):
        value = pointer_value(source, cell.source.path)
        if "omitted by disclosure policy]" in cell.display_text:
            assert cell.raw_value is None and cell.display_value is None
        else:
            assert type(cell.raw_value) is type(value)
            assert cell.raw_value == value
    assert before == report_run.model_dump_json()
    assert document == compose_report(report_run)
    assert document.semantic_hash == compose_report(report_run).semantic_hash
    with pytest.raises(FrozenInstanceError):
        document.report_schema_version = 9  # type: ignore[misc]


def test_complete_ledger_preserves_zero_outgoing_and_all_terms(
    reference_bytes: bytes,
) -> None:
    project = json.loads(reference_bytes)
    sources = project["scenarios"][0]["system"]["heat_sources"]
    template = sources[0]
    for index in range(40):
        sources.append(
            {
                **template,
                "source_id": f"extra-{index}",
                "power": {"value": 0.0, "unit": "W"},
            }
        )
    run = analyze_project_bytes(json.dumps(project).encode())
    assert isinstance(run, AnalysisRun)
    document = compose_report(run, policy=ReportPolicy(include_figures=False))
    ledger = document.sections[5].tables[0]
    values = {
        cell.source.path: cell.raw_value for row in ledger.rows for cell in row.cells
    }
    zero_index = next(
        index
        for index, item in enumerate(run.contributions)
        if item.owner_id == "extra-0"
    )
    assert values[f"/contributions/{zero_index}/heat_current_w"] == 0.0
    assert any(
        value < 0
        for path, value in values.items()
        if path.endswith("signed_heat_w") and isinstance(value, float)
    )
    assert len({path.split("/")[2] for path in values}) == len(run.contributions)


def test_privacy_and_deduplicated_provenance(
    reference_bytes: bytes, tmp_path: Path
) -> None:
    project = json.loads(reference_bytes)
    scenario = project["scenarios"][0]
    scenario["assumption_notes"] = [
        "Private experiment label",
        str(tmp_path / "secret.csv"),
    ]
    citation = {"citation": "Example <paper> & details", "persistent_id": "doi:example"}
    provenance = {
        "citations": [citation],
        "license": {"identifier": "CC-BY-4.0", "redistribution": "allowed"},
    }
    scenario["system"]["thermal_paths"][0]["material"]["provenance"] = provenance
    scenario["system"]["nodes"][1]["capacity"]["record"]["provenance"] = provenance
    project["extensions"] = {"private.example": {"value": "password=secret-value"}}
    run = analyze_project_bytes(json.dumps(project).encode())
    assert isinstance(run, AnalysisRun)
    safe = compose_report(run)
    public = compose_report(run, policy=ReportPolicy(include_authored_text=True))
    assert "Private experiment label" not in safe.to_json()
    assert "Private experiment label" in public.to_json()
    for document in (safe, public):
        assert "secret.csv" not in document.to_json()
        assert "secret-value" not in document.to_json()
        citations = document.sections[10].citations
        assert len(citations) == 1 and len(citations[0].bindings) == 2
        assert "conductivity_model" in " ".join(
            cell.source.path
            for row in document.sections[2].tables[0].rows
            for cell in row.cells
        )
    assert "Example <paper> & details" in public.to_json()
    assert safe.semantic_hash != public.semantic_hash


def diff_execution(reference_bytes: bytes) -> DiffExecution:
    project: Any = json.loads(reference_bytes)
    second = json.loads(json.dumps(project["scenarios"][0]))
    second["scenario_id"] = "alternative"
    second["system"]["heat_sources"][0]["power"]["value"] = 0.0
    project["scenarios"].append(second)
    execution = compare_project_execution_bytes(
        json.dumps(project).encode(), baseline_scenario_id="baseline"
    )
    assert isinstance(execution, DiffExecution)
    return execution


def test_diff_uses_exact_runs_and_retains_unavailable_sections(
    reference_bytes: bytes,
) -> None:
    execution = diff_execution(reference_bytes)
    full = compose_diff_report(execution.diff, runs=execution.runs)
    missing = compose_diff_report(execution.diff)
    assert len(full.sources) == 3 and len(missing.sources) == 1
    assert len(full.sections[5].tables) == 2
    assert "not supplied" in missing.sections[5].notes[0]
    assert "baseline" in missing.to_json() and "alternative" in missing.to_json()
    assert compose_report(execution.runs[0], diff=execution.diff)
    with pytest.raises(ReportError, match="duplicate"):
        compose_diff_report(execution.diff, runs=(execution.runs[0],) * 2)
    unrelated = analyze_project_bytes(reference_bytes)
    assert isinstance(unrelated, AnalysisRun)
    with pytest.raises(ReportError) as caught:
        compose_report(unrelated, diff=execution.diff)
    assert caught.value.code == "REPORT_RUN_MISMATCH"


def test_limits_reject_instead_of_truncating(report_run: AnalysisRun) -> None:
    with pytest.raises(ReportError) as caught:
        compose_report(report_run, policy=ReportPolicy(max_cells=1))
    assert caught.value.code == "REPORT_LIMIT_EXCEEDED"
    with pytest.raises(ReportError):
        ReportPolicy(max_pages=0)
    document = compose_report(report_run)
    with pytest.raises(ReportError):
        replace(document, sections=document.sections[:-1])
