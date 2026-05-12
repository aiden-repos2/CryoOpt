import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from tests.unit.io.diff_support import diff_fixture

import cryoopt.visualization as visualization
from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.export_manifest import verify_export_bundle
from cryoopt.application.export_result import (
    ExportErrorKind,
    ResultExportError,
    export_manifest_json,
    export_result_file,
)
from cryoopt.application.run_context import RunContext
from cryoopt.contracts.run import AnalysisRun, RunEnvironment
from cryoopt.io import export_manifest as manifest_io
from cryoopt.io.diff_json import write_scenario_diff
from cryoopt.io.run_json import write_analysis_run
from cryoopt.visualization import RenderedFigure


def _run_path(tmp_path: Path, reference_bytes: bytes) -> tuple[Path, AnalysisRun]:
    outcome = analyze_project_bytes(
        reference_bytes,
        context=RunContext(
            run_id="run-export-service",
            created_at_utc=datetime(2026, 8, 4, 12, tzinfo=UTC),
            environment=RunEnvironment(
                python_version="3.12.0",
                platform="test",
                dependencies=("pydantic==2.10", "scipy==1.15"),
            ),
        ),
    )
    assert isinstance(outcome, AnalysisRun)
    path = tmp_path / "run.json"
    write_analysis_run(path, outcome)
    return path, outcome


def _assert_manifest_reconciles(destination: Path) -> None:
    payload = json.loads((destination / "manifest.json").read_bytes())
    filenames = tuple(item["filename"] for item in payload["files"])

    assert filenames == tuple(sorted(filenames))
    assert "manifest.json" not in filenames
    assert set(path.name for path in destination.iterdir()) == {
        *filenames,
        "manifest.json",
    }
    for item in payload["files"]:
        data = (destination / item["filename"]).read_bytes()
        assert item["byte_size"] == len(data)
        assert item["sha256"] == f"sha256:{hashlib.sha256(data).hexdigest()}"


def test_run_export_is_deterministic_and_reconciles_every_file(
    tmp_path: Path, reference_bytes: bytes
) -> None:
    source, run = _run_path(tmp_path, reference_bytes)
    original = source.read_bytes()
    first_directory = tmp_path / "bundle-a"
    second_directory = tmp_path / "bundle-b"

    first = export_result_file(source, first_directory)
    second = export_result_file(source, second_directory)

    assert first == second
    manifest_bytes = (first_directory / "manifest.json").read_bytes()
    assert export_manifest_json(first) == manifest_bytes
    assert first.project_id == run.input.project_id
    assert first.scenario_fingerprint == run.input.input_fingerprint
    assert first.result_fingerprint == run.result_fingerprint
    assert source.read_bytes() == original
    _assert_manifest_reconciles(first_directory)
    _assert_manifest_reconciles(second_directory)
    assert verify_export_bundle(first_directory) == first
    assert verify_export_bundle(second_directory) == second


def test_diff_export_uses_diff_tables_and_identity(tmp_path: Path) -> None:
    diff = diff_fixture()
    source = tmp_path / "diff.json"
    destination = tmp_path / "diff-bundle"
    write_scenario_diff(source, diff)

    manifest = export_result_file(source, destination)

    assert manifest.artifact_type.value == "scenario_comparison"
    assert manifest.diff_fingerprint == diff.diff_fingerprint
    assert manifest.scenario_id is None
    assert tuple(item.filename for item in manifest.files) == (
        "comparison_bases.csv",
        "comparison_diagnostics.csv",
        "comparison_metrics.csv",
        "comparison_outcomes.csv",
        "comparison_summary.csv",
    )
    _assert_manifest_reconciles(destination)


def test_oversized_manifest_leaves_no_partial_export(
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, _ = _run_path(tmp_path, reference_bytes)
    destination = tmp_path / "bundle"
    monkeypatch.setattr(manifest_io, "MAX_EXPORT_MANIFEST_BYTES", 100)

    with pytest.raises(ResultExportError) as raised:
        export_result_file(source, destination)

    assert raised.value.code == "EXPORT_OUTPUT_INVALID"
    assert not destination.exists()
    assert tuple(tmp_path.iterdir()) == (source,)


def test_run_figures_are_lazy_normalized_and_manifested(
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, _ = _run_path(tmp_path, reference_bytes)
    captured: list[tuple[str, ...]] = []

    def fake_render(
        _run: AnalysisRun, formats: tuple[str, ...]
    ) -> tuple[RenderedFigure, ...]:
        captured.append(formats)
        return (
            RenderedFigure("z-profile.svg", b"<svg/>", "image/svg+xml"),
            RenderedFigure("a-budget.png", b"png", "image/png"),
        )

    monkeypatch.setattr(visualization, "render_run_figures", fake_render)
    manifest = export_result_file(
        source,
        tmp_path / "figures",
        figure_formats=("svg", "png", "svg"),
    )

    assert captured == [("png", "svg")]
    assert manifest.requested_figure_formats == ("png", "svg")
    entries = {item.filename: item for item in manifest.files}
    assert entries["a-budget.png"].media_type == "image/png"
    assert entries["z-profile.svg"].media_type == "image/svg+xml"


def test_invalid_document_and_diff_figures_are_typed(tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.json"
    invalid.write_text("{}", encoding="utf-8")
    with pytest.raises(ResultExportError) as invalid_error:
        export_result_file(invalid, tmp_path / "invalid-bundle")
    assert invalid_error.value.kind is ExportErrorKind.INVALID_RESULT
    assert invalid_error.value.code == "EXPORT_ARTIFACT_INVALID"

    diff = diff_fixture()
    source = tmp_path / "diff.json"
    write_scenario_diff(source, diff)
    with pytest.raises(ResultExportError) as figure_error:
        export_result_file(source, tmp_path / "unsupported", figure_formats=("png",))
    assert figure_error.value.kind is ExportErrorKind.RENDER
    assert figure_error.value.code == "EXPORT_COMPARISON_FIGURES_UNSUPPORTED"
    assert not (tmp_path / "unsupported").exists()


def test_nonempty_and_source_destinations_are_refused_without_changes(
    tmp_path: Path, reference_bytes: bytes
) -> None:
    source, _ = _run_path(tmp_path, reference_bytes)
    source_bytes = source.read_bytes()
    destination = tmp_path / "nonempty"
    destination.mkdir()
    marker = destination / "keep.txt"
    marker.write_text("keep", encoding="utf-8")

    for target in (destination, source):
        with pytest.raises(ResultExportError) as raised:
            export_result_file(source, target)
        assert raised.value.kind is ExportErrorKind.DESTINATION

    assert marker.read_text(encoding="utf-8") == "keep"
    assert source.read_bytes() == source_bytes


def test_publish_failure_cleans_staging_and_restores_empty_destination(
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, _ = _run_path(tmp_path, reference_bytes)
    destination = tmp_path / "bundle"
    destination.mkdir()

    def fail_replace(source_path: Path, destination_path: Path) -> None:
        del source_path, destination_path
        raise OSError("synthetic publish failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(ResultExportError) as raised:
        export_result_file(source, destination)

    assert raised.value.kind is ExportErrorKind.WRITE
    assert raised.value.code == "EXPORT_WRITE_FAILED"
    assert destination.is_dir()
    assert tuple(destination.iterdir()) == ()
    assert tuple(tmp_path.glob(".bundle.*")) == ()
