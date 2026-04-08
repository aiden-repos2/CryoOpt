import json
import subprocess
import sys
from argparse import Namespace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.export_manifest import (
    ExportManifest,
    ExportSourceType,
)
from cryoopt.application.export_result import ExportErrorKind
from cryoopt.application.run_context import RunContext
from cryoopt.cli import app, export
from cryoopt.contracts.run import AnalysisRun, EngineIdentity, RunEnvironment
from cryoopt.io.run_json import write_analysis_run

HASH = "sha256:" + "1" * 64


def _run(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "cryoopt", *arguments],
        check=False,
        capture_output=True,
        text=True,
    )


def _document(tmp_path: Path, reference_bytes: bytes) -> Path:
    outcome = analyze_project_bytes(
        reference_bytes,
        context=RunContext(
            run_id="run-export-cli",
            created_at_utc=datetime(2026, 8, 4, 12, tzinfo=UTC),
            environment=RunEnvironment(
                python_version="3.12.0",
                platform="test",
                dependencies=("pint==0.24", "pydantic==2.10", "scipy==1.15"),
            ),
        ),
    )
    assert isinstance(outcome, AnalysisRun)
    path = tmp_path / "run.json"
    write_analysis_run(path, outcome)
    return path


def _manifest(formats: tuple[str, ...]) -> ExportManifest:
    return ExportManifest(
        export_schema_version=1,
        artifact_type=ExportSourceType.ANALYSIS_RUN,
        project_id="project-1",
        project_fingerprint=HASH,
        artifact_hash=HASH,
        exporter=EngineIdentity(package_version="0.1.0.dev0"),
        environment=RunEnvironment(
            python_version="3.12.0",
            platform="test",
            dependencies=(),
        ),
        requested_figure_formats=formats,
        files=(),
        scenario_id="baseline",
        scenario_fingerprint=HASH,
        result_fingerprint=HASH,
    )


def test_export_command_emits_the_written_manifest(
    tmp_path: Path,
    reference_bytes: bytes,
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = _document(tmp_path, reference_bytes)
    destination = tmp_path / "bundle"

    exit_code = app.main(["export", str(result), "--output", str(destination)])
    stdout = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert stdout["export_schema_version"] == 1
    assert stdout["artifact_type"] == "analysis_run"
    assert stdout["requested_figure_formats"] == []
    assert json.loads((destination / "manifest.json").read_text()) == stdout
    assert all((destination / item["filename"]).is_file() for item in stdout["files"])


@pytest.mark.parametrize(
    ("choice", "expected"),
    [
        ("none", ()),
        ("png", ("png",)),
        ("svg", ("svg",)),
        ("both", ("png", "svg")),
    ],
)
def test_figure_choices_map_to_canonical_format_tuples(
    choice: str,
    expected: tuple[str, ...],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    captured: list[tuple[str, ...]] = []

    def fake_export(
        _document_path: str,
        _output_directory: str,
        *,
        figure_formats: tuple[str, ...] = (),
    ) -> ExportManifest:
        captured.append(figure_formats)
        return _manifest(figure_formats)

    monkeypatch.setattr(export, "export_result_file", fake_export)
    exit_code = app.main(
        [
            "export",
            str(tmp_path / "document.json"),
            "--output",
            str(tmp_path / "bundle"),
            "--figures",
            choice,
        ]
    )

    assert exit_code == 0
    assert captured == [expected]
    assert tuple(json.loads(capsys.readouterr().out)["requested_figure_formats"]) == (
        expected
    )


def test_invalid_document_and_nonempty_destination_are_typed(
    tmp_path: Path,
    reference_bytes: bytes,
    capsys: pytest.CaptureFixture[str],
) -> None:
    invalid = tmp_path / "invalid.json"
    invalid.write_text("{}", encoding="utf-8")
    invalid_code = app.main(
        ["export", str(invalid), "--output", str(tmp_path / "invalid-bundle")]
    )
    invalid_envelope = json.loads(capsys.readouterr().out)

    assert invalid_code == 3
    assert invalid_envelope["status"] == "artifact_error"
    assert invalid_envelope["diagnostics"][0]["code"]

    result = _document(tmp_path, reference_bytes)
    destination = tmp_path / "nonempty"
    destination.mkdir()
    marker = destination / "keep.txt"
    marker.write_text("keep", encoding="utf-8")
    destination_code = app.main(["export", str(result), "--output", str(destination)])
    destination_envelope = json.loads(capsys.readouterr().out)

    assert destination_code == 7
    assert destination_envelope["status"] == "export_error"
    assert marker.read_text(encoding="utf-8") == "keep"


def test_expected_error_kinds_have_reserved_exit_codes() -> None:
    for kind in ExportErrorKind:
        expected = 3 if kind is ExportErrorKind.INVALID_RESULT else 7
        assert export._export_exit_code(kind) == expected


def test_syntax_and_unexpected_failures_keep_reserved_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    syntax = _run(
        "export",
        str(tmp_path / "document.json"),
        "--output",
        str(tmp_path / "bundle"),
        "--figures",
        "jpeg",
    )
    assert syntax.returncode == 2
    assert syntax.stdout == ""

    def fail(_arguments: Namespace) -> int:
        raise RuntimeError("synthetic defect")

    monkeypatch.setattr(app, "run_export", fail)
    exit_code = app.main(
        ["export", str(tmp_path / "unused.json"), "--output", str(tmp_path / "out")]
    )
    assert exit_code == 10
    assert json.loads(capsys.readouterr().out)["status"] == "internal_error"
