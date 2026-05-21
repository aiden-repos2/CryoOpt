"""Incomplete outcomes, unit mapping and long authored PDF text."""

import json
from io import BytesIO

import pytest

from cryoopt import analyze_project_bytes, compare_project_execution_bytes
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.contracts.run import AnalysisRun
from cryoopt.reporting import ReportPolicy, compose_diff_report, compose_report
from cryoopt.reporting.audit_layout import audit_layout


def test_invalid_diff_outcome_stays_visible(reference_bytes: bytes) -> None:
    project = json.loads(reference_bytes)
    alternative = json.loads(json.dumps(project["scenarios"][0]))
    alternative["scenario_id"] = "deliberately-invalid"
    alternative["system"]["thermal_paths"][0]["material"] = {
        "source_kind": "catalog",
        "catalog_id": "missing-catalog",
        "record_id": "missing-record",
        "record_version": "1.0.0",
    }
    project["scenarios"].append(alternative)
    project["catalog_manifests"] = [
        {
            "catalog_id": "missing-catalog",
            "catalog_version": "1.0.0",
            "content_hash": "sha256:" + "0" * 64,
            "source_kind": "bundled",
            "expected_evidence_status": "unreviewed",
            "expected_licensing_status": "user_supplied",
        }
    ]
    execution = compare_project_execution_bytes(
        json.dumps(project).encode(), baseline_scenario_id="baseline"
    )
    assert isinstance(execution, DiffExecution)
    document = compose_diff_report(
        execution.diff,
        runs=execution.runs,
        policy=ReportPolicy(include_figures=False),
    )
    assert len(execution.validation_reports) == 1
    cells = [cell for row in document.sections[7].tables[0].rows for cell in row.cells]
    assert any(cell.raw_value == "deliberately-invalid" for cell in cells)
    assert any(cell.raw_value == "outcome_unavailable" for cell in cells)
    assert any(
        cell.source.path.endswith("/source_value") and cell.raw_value is None
        for cell in cells
    )
    assert all(
        cell.unit == "W"
        for cell in cells
        if "/metrics/0/cells/" in cell.source.path
        and cell.source.path.endswith("/source_value")
    )
    assert all(
        cell.unit == "1"
        for cell in cells
        if cell.source.path.endswith("/relative_delta")
    )
    for section in document.sections:
        assert section.statuses
    layout = audit_layout(document)
    aliases = {alias: prefix for prefix, alias in layout.item_prefixes}
    reconstructed = set()
    for source, groups in layout.rows:
        for group in groups:
            for item in group.expand():
                prefix, separator, suffix = item.partition(":")
                expanded = aliases.get(prefix, prefix) + separator + suffix
                reconstructed.add((expanded, source))
    assert reconstructed == {(item.item_id, item.source) for item in document.audit}


def test_long_unicode_authored_text_escapes_and_paginates(
    reference_bytes: bytes,
) -> None:
    pytest.importorskip("reportlab")
    pypdf = pytest.importorskip("pypdf")
    from cryoopt.reporting.pdf_backend import render_report_pdf

    project = json.loads(reference_bytes)
    note = "Safety <tag> & quotation; µ Ω 中文. " + "Long authored condition. " * 30
    project["scenarios"][0]["assumption_notes"] = [note]
    run = analyze_project_bytes(json.dumps(project).encode())
    assert isinstance(run, AnalysisRun)
    document = compose_report(
        run, policy=ReportPolicy(include_authored_text=True, include_figures=False)
    )
    data = render_report_pdf(document, {})
    reader = pypdf.PdfReader(BytesIO(data))
    text = "\n".join(page.extract_text() for page in reader.pages)
    assert "Safety <tag> & quotation" in text
    assert "[U+4E2D]" in text
    assert "Long authored condition" in text
    assert "\u25a0" not in text
