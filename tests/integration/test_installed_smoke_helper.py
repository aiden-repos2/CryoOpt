import json
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).parents[2]
HELPER = ROOT / "tools/smoke_installed_package.py"


def test_installed_smoke_helper_runs_from_an_unrelated_directory(
    tmp_path: Path,
) -> None:
    report = tmp_path / "evidence" / "smoke.json"
    result = subprocess.run(
        [sys.executable, str(HELPER), "--report", str(report)],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    payload = cast(dict[str, Any], json.loads(result.stdout))

    assert result.returncode == 0
    assert json.loads(report.read_text(encoding="utf-8")) == payload
    assert payload["status"] == "passed"
    assert payload["results"]["validate"] == "valid"
    assert payload["results"]["analyze"] == "complete"
    assert payload["results"]["api_validate"] == "valid"
    assert payload["results"]["api_analyze"] == "complete"
    assert payload["results"]["compare"] == "complete"
    assert payload["results"]["export_files"] > 1
    assert payload["results"]["svg_files"] > 0
    assert payload["environment"]["cryoopt_version"]


def test_installed_smoke_helper_writes_failure_evidence(tmp_path: Path) -> None:
    report = tmp_path / "failed-smoke.json"
    result = subprocess.run(
        [sys.executable, "-S", str(HELPER), "--report", str(report)],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    payload = cast(dict[str, Any], json.loads(result.stdout))

    assert result.returncode == 1
    assert payload["status"] == "failed"
    assert json.loads(report.read_text(encoding="utf-8")) == payload
