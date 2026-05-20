import hashlib
import json
import os
from pathlib import Path

import pytest
from tests.unit.io.diff_support import diff_fixture

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.export_manifest import verify_export_bundle
from cryoopt.application.export_result import (
    ExportErrorKind,
    ResultExportError,
    export_manifest_json,
    export_result_bytes,
    export_result_file,
)
from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.diff_json import scenario_diff_json
from cryoopt.io.run_json import analysis_run_json


def _document_bytes(kind: str, reference_bytes: bytes) -> bytes:
    if kind == "diff":
        return scenario_diff_json(diff_fixture())
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    return analysis_run_json(run)


def _forbidden(*args: object, **kwargs: object) -> None:
    raise AssertionError("byte export must not read a source file or run analysis")


@pytest.mark.parametrize(
    ("kind", "formats", "existing_empty"),
    [
        ("run", (), False),
        ("run", ("png",), True),
        ("run", ("svg",), False),
        ("run", ("svg", "png", "svg"), True),
        ("diff", (), False),
    ],
)
def test_byte_and_file_exports_have_identical_files_formats_and_hashes(
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    formats: tuple[str, ...],
    existing_empty: bool,
) -> None:
    data = _document_bytes(kind, reference_bytes)
    source = tmp_path / "result.json"
    source.write_bytes(data)
    file_directory, byte_directory = tmp_path / "file", tmp_path / "bytes"
    file_manifest = export_result_file(source, file_directory, figure_formats=formats)
    if existing_empty:
        byte_directory.mkdir()
    monkeypatch.setattr("cryoopt.application.export_result.read_run_bytes", _forbidden)
    monkeypatch.setattr(
        "cryoopt.application.analyze_project.evaluate_thermal_budget", _forbidden
    )
    byte_manifest = export_result_bytes(data, byte_directory, figure_formats=formats)

    assert byte_manifest == file_manifest
    assert byte_manifest.requested_figure_formats == tuple(sorted(set(formats)))
    assert verify_export_bundle(byte_directory) == byte_manifest
    assert (byte_directory / "manifest.json").read_bytes() == export_manifest_json(
        byte_manifest
    )
    expected_names = {"manifest.json", *(item.filename for item in byte_manifest.files)}
    assert {path.name for path in byte_directory.iterdir()} == expected_names
    assert {path.name for path in file_directory.iterdir()} == expected_names
    for filename in expected_names:
        assert (byte_directory / filename).read_bytes() == (
            file_directory / filename
        ).read_bytes()
    for item in byte_manifest.files:
        exported = (byte_directory / item.filename).read_bytes()
        assert item.byte_size == len(exported)
        assert item.sha256 == "sha256:" + hashlib.sha256(exported).hexdigest()
    assert source.read_bytes() == data
    assert set(tmp_path.iterdir()) == {source, file_directory, byte_directory}


@pytest.mark.parametrize(
    "data",
    (b"{}", b"[]", b"not json", b"\xff", b'{"x":0,"x":1}', b'{"x":NaN}'),
)
def test_malformed_bytes_never_create_an_export(tmp_path: Path, data: bytes) -> None:
    with pytest.raises(ResultExportError) as raised:
        export_result_bytes(data, tmp_path / "bundle")
    assert raised.value.kind is ExportErrorKind.INVALID_RESULT
    assert raised.value.code == "EXPORT_ARTIFACT_INVALID"
    assert not tuple(tmp_path.iterdir())


@pytest.mark.parametrize("kind", ("run", "diff"))
def test_tampered_sealed_bytes_are_rejected(
    tmp_path: Path, reference_bytes: bytes, kind: str
) -> None:
    document = json.loads(_document_bytes(kind, reference_bytes))
    document["artifact_hash"] = "sha256:" + "0" * 64
    with pytest.raises(ResultExportError) as raised:
        export_result_bytes(json.dumps(document).encode(), tmp_path / "bundle")
    assert raised.value.kind is ExportErrorKind.INVALID_RESULT
    assert not tuple(tmp_path.iterdir())


def test_byte_export_obeys_both_bounded_document_parsers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("cryoopt.io.run_json.MAX_RUN_BYTES", 10)
    monkeypatch.setattr("cryoopt.io.diff_json.MAX_DIFF_BYTES", 10)
    with pytest.raises(ResultExportError) as raised:
        export_result_bytes(b" " * 11, tmp_path / "bundle")
    assert raised.value.kind is ExportErrorKind.INVALID_RESULT
    assert not tuple(tmp_path.iterdir())


@pytest.mark.parametrize("target_kind", ("nonempty", "file", "symlink", "broken_link"))
def test_byte_export_preserves_unsafe_destinations(
    tmp_path: Path, target_kind: str
) -> None:
    data = scenario_diff_json(diff_fixture())
    destination = tmp_path / "bundle"
    untouched = tmp_path / "untouched"
    untouched.mkdir()
    marker = untouched / "keep.txt"
    marker.write_bytes(b"keep")
    if target_kind == "nonempty":
        destination.mkdir()
        (destination / "original.txt").write_bytes(b"original")
    elif target_kind == "file":
        destination.write_bytes(b"original")
    else:
        target = untouched if target_kind == "symlink" else tmp_path / "missing"
        destination.symlink_to(target, target_is_directory=True)
    original_paths = set(tmp_path.iterdir())

    with pytest.raises(ResultExportError) as raised:
        export_result_bytes(data, destination)

    assert raised.value.kind is ExportErrorKind.DESTINATION
    assert raised.value.code == "EXPORT_DESTINATION_INVALID"
    assert marker.read_bytes() == b"keep"
    assert set(tmp_path.iterdir()) == original_paths
    if target_kind == "nonempty":
        assert (destination / "original.txt").read_bytes() == b"original"
    elif target_kind == "file":
        assert destination.read_bytes() == b"original"
    else:
        assert destination.is_symlink()


@pytest.mark.parametrize(
    ("formats", "code"),
    [
        (("png",), "EXPORT_COMPARISON_FIGURES_UNSUPPORTED"),
        (("svg",), "EXPORT_COMPARISON_FIGURES_UNSUPPORTED"),
        (("pdf",), "EXPORT_FIGURE_FORMAT_INVALID"),
    ],
)
def test_diff_byte_export_keeps_v1_figure_restrictions(
    tmp_path: Path, formats: tuple[str, ...], code: str
) -> None:
    with pytest.raises(ResultExportError) as raised:
        export_result_bytes(
            scenario_diff_json(diff_fixture()),
            tmp_path / "bundle",
            figure_formats=formats,
        )
    assert raised.value.kind is ExportErrorKind.RENDER
    assert raised.value.code == code
    assert not tuple(tmp_path.iterdir())


def test_failed_byte_publication_restores_empty_destination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = tmp_path / "bundle"
    destination.mkdir()

    def fail_replace(source: Path, target: Path) -> None:
        raise OSError("synthetic publication failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(ResultExportError) as raised:
        export_result_bytes(scenario_diff_json(diff_fixture()), destination)
    assert raised.value.kind is ExportErrorKind.WRITE
    assert destination.is_dir() and not tuple(destination.iterdir())
    assert tuple(tmp_path.iterdir()) == (destination,)
