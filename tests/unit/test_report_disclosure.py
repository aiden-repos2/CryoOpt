"""Inline model inputs remain visible; restricted and resolved data do not."""

import json
from dataclasses import replace
from pathlib import Path

from cryoopt import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.reporting import ReportPolicy, compose_report
from cryoopt.reporting.privacy import disclose_cell
from cryoopt.visualization.view_types import DisplayCell, SourceRef


def test_inline_numeric_models_and_knots_are_retained(reference_bytes: bytes) -> None:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    document = compose_report(run)
    cells = [cell for row in document.sections[2].tables[0].rows for cell in row.cells]
    conductivity = next(
        cell for cell in cells if cell.source.path.endswith("/conductivity/value")
    )
    assert conductivity.raw_value == 0.1 and conductivity.unit == "W/(m*K)"
    for figure in document.sections[8].figures:
        if figure.view.kind == "cooling_curve":
            record_cells = [
                cell
                for row in figure.view.rows
                for cell in row.cells
                if "/record/" in cell.source.path and isinstance(cell.raw_value, float)
            ]
            assert record_cells


def test_explicitly_restricted_inline_record_excludes_numeric_payload(
    reference_bytes: bytes,
) -> None:
    project = json.loads(reference_bytes)
    record = project["scenarios"][0]["system"]["nodes"][1]["capacity"]["record"]
    record["provenance"] = {"license": {"redistribution": "prohibited"}}
    run = analyze_project_bytes(json.dumps(project).encode())
    assert isinstance(run, AnalysisRun)
    document = compose_report(run, policy=ReportPolicy(include_authored_text=True))
    paths = [
        cell.source.path
        for row in document.sections[2].tables[0].rows
        for cell in row.cells
    ]
    assert not any("/record/capacity_model/" in path for path in paths)
    assert any("/material/conductivity_model/" in path for path in paths)
    for figure in document.sections[8].figures:
        for row in figure.view.rows:
            for cell in row.cells:
                if "/record/" in cell.source.path:
                    assert (
                        cell.raw_value is None
                        and "disclosure policy" in cell.display_text
                    )
    assert "prohibited" in document.to_json()


def test_catalog_resolved_properties_stay_excluded() -> None:
    path = (
        Path(__file__).resolve().parents[2]
        / "examples"
        / "golden"
        / "gld_009"
        / "project.json"
    )
    scenario_id = json.loads(path.read_bytes())["scenarios"][0]["scenario_id"]
    run = analyze_project_bytes(
        path.read_bytes(), scenario_id=scenario_id, source_path=path
    )
    assert isinstance(run, AnalysisRun)
    assert run.catalog_snapshot
    document = compose_report(run)
    paths = [
        cell.source.path
        for row in document.sections[2].tables[0].rows
        for cell in row.cells
    ]
    assert not any("/record/capacity_model/" in item for item in paths)
    assert any(
        "/catalog_snapshot/" in cell.source.path
        for table in document.sections[10].tables
        for row in table.rows
        for cell in row.cells
    )


def test_absolute_paths_stay_private_even_with_authored_text_enabled() -> None:
    policy = ReportPolicy(include_authored_text=True)
    cell = DisplayCell(
        "test",
        SourceRef("sha256:" + "a" * 64, "/diagnostics/0/message"),
        "/data/private.csv",
        None,
        "/data/private.csv",
        None,
        "/data/private.csv",
    )
    assert disclose_cell(cell, policy).raw_value is None
    pointer = replace(
        cell,
        source=SourceRef(cell.source.checksum, "/diagnostics/0/path"),
        raw_value="/system/nodes/0",
        display_value="/system/nodes/0",
        display_text="/system/nodes/0",
    )
    assert disclose_cell(pointer, policy).raw_value == "/system/nodes/0"
    citation = replace(
        cell,
        source=SourceRef(cell.source.checksum, "/provenance/citations/0/url"),
        raw_value="https://example.org/source",
        display_value="https://example.org/source",
        display_text="https://example.org/source",
    )
    assert disclose_cell(citation, policy).raw_value == "https://example.org/source"
    windows_path = replace(cell, raw_value="C:\\private\\record.csv")
    assert disclose_cell(windows_path, policy).raw_value is None
