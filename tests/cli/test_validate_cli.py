import json
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import pytest

from cryoopt.cli import app


def _run(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "cryoopt", *arguments],
        check=False,
        capture_output=True,
        text=True,
    )


def test_validate_command_returns_machine_report(
    tmp_path: Path, reference_bytes: bytes
) -> None:
    project = tmp_path / "project.json"
    project.write_bytes(reference_bytes)

    result = _run("validate", str(project), "--compact")

    assert result.returncode == 0
    assert result.stderr == ""
    assert "\n" not in result.stdout.rstrip("\n")
    assert ": " not in result.stdout
    assert json.loads(result.stdout)["status"] == "valid"


def test_invalid_and_missing_projects_use_stable_codes(tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"schema_version": 999}', encoding="utf-8")

    invalid_result = _run("validate", str(invalid), "--compact")
    missing_result = _run("validate", str(tmp_path / "missing.json"), "--compact")

    assert invalid_result.returncode == 3
    assert json.loads(invalid_result.stdout)["status"] == "invalid"
    assert missing_result.returncode == 4
    assert json.loads(missing_result.stdout)["status"] == "resource_error"


def test_direct_cli_writes_the_same_typed_report(
    tmp_path: Path,
    reference_bytes: bytes,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project = tmp_path / "project.json"
    report_path = tmp_path / "validation.json"
    project.write_bytes(reference_bytes)

    exit_code = app.main(
        ["validate", str(project), "--output", str(report_path), "--compact"]
    )

    stdout_report = json.loads(capsys.readouterr().out)
    file_report = json.loads(report_path.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert stdout_report == file_report


def test_direct_cli_maps_resource_and_output_failures(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing_code = app.main(
        ["validate", str(tmp_path / "missing.json"), "--compact"]
    )
    assert missing_code == 4
    capsys.readouterr()

    project = tmp_path / "project.json"
    project.write_text('{"schema_version": 999}', encoding="utf-8")
    output_directory = tmp_path / "existing-directory"
    output_directory.mkdir()
    output_code = app.main(
        ["validate", str(project), "--output", str(output_directory), "--compact"]
    )
    envelope = json.loads(capsys.readouterr().out)
    assert output_code == 7
    assert envelope["status"] == "output_error"


def test_direct_cli_maps_unexpected_defects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail(_arguments: Namespace) -> int:
        raise RuntimeError("synthetic defect")

    monkeypatch.setattr(app, "run_validate", fail)
    exit_code = app.main(["validate", str(tmp_path / "unused.json")])
    envelope = json.loads(capsys.readouterr().out)

    assert exit_code == 10
    assert envelope["status"] == "internal_error"


def test_output_cannot_overwrite_source_project(
    tmp_path: Path,
    reference_bytes: bytes,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project = tmp_path / "project.json"
    project.write_bytes(reference_bytes)

    exit_code = app.main(
        ["validate", str(project), "--output", str(project), "--compact"]
    )

    assert exit_code == 7
    assert json.loads(capsys.readouterr().out)["status"] == "output_error"
    assert project.read_bytes() == reference_bytes
