"""JSON output remains UTF-8 when Windows pipes use a legacy code page."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


def _run(*arguments: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-m", "cryoopt", *arguments],
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
        check=False,
        capture_output=True,
    )


@pytest.mark.parametrize("command", ("validate", "analyze"))
def test_unicode_project_and_pipe_match_saved_json(
    tmp_path: Path, reference_bytes: bytes, command: str
) -> None:
    document = json.loads(reference_bytes)
    title = "Thermal budget: ΔT and μW"
    document["metadata"]["title"] = title
    project = tmp_path / "Ω sensor project.json"
    project.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    output = tmp_path / "result.json"

    result = _run(command, str(project), "--output", str(output), "--compact")

    assert result.returncode == 0, result.stderr
    assert title.encode("utf-8") in result.stdout
    assert json.loads(result.stdout.decode("utf-8")) == json.loads(output.read_bytes())


@pytest.mark.parametrize("command", ("validate", "analyze"))
def test_missing_unicode_path_preserves_resource_error(
    tmp_path: Path, command: str
) -> None:
    missing = tmp_path / "Ω missing project.json"

    result = _run(command, str(missing), "--compact")

    assert result.returncode == 4, result.stderr
    report = json.loads(result.stdout.decode("utf-8"))
    assert report["status"] == "resource_error"
    assert report["source_name"] == missing.name
    assert not missing.exists()
