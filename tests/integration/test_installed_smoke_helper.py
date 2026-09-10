import json
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

from cryoopt.io.export_manifest import verify_export_bundle
from cryoopt.io.run_json import load_analysis_run

ROOT = Path(__file__).parents[2]
HELPER = ROOT / "tools/smoke_installed_package.py"


def test_installed_smoke_helper_runs_from_an_unrelated_directory(
    tmp_path: Path,
) -> None:
    report = tmp_path / "evidence" / "smoke.json"
    run_path = tmp_path / "evidence" / "sealed-run.json"
    export_path = tmp_path / "evidence" / "export"
    result = subprocess.run(
        [
            sys.executable,
            str(HELPER),
            "--report",
            str(report),
            "--cell-id",
            "macos-15-py3.12",
            "--source-revision",
            "a" * 40,
            "--distribution-kind",
            "wheel",
            "--distribution-filename",
            "cryoopt-test.whl",
            "--distribution-sha256",
            "sha256:" + "b" * 64,
            "--run-file",
            str(run_path),
            "--export-bundle",
            str(export_path),
        ],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    payload = cast(dict[str, Any], json.loads(result.stdout))

    assert result.returncode == 0
    assert json.loads(report.read_text(encoding="utf-8")) == payload
    assert payload["status"] == "passed"
    assert payload["candidate"]["source_revision"] == "a" * 40
    assert payload["candidate"]["distribution"]["sha256"] == "sha256:" + "b" * 64
    assert payload["results"]["validate"] == "valid"
    assert payload["results"]["analyze"] == "complete"
    assert payload["results"]["api_validate"] == "valid"
    assert payload["results"]["api_analyze"] == "complete"
    assert payload["results"]["compare"] == "complete"
    assert payload["results"]["optimization_api"] == "complete"
    assert payload["results"]["optimization_cli"] == "complete"
    assert payload["results"]["optimization_evaluated_count"] == 1
    assert payload["results"]["optimization_reopen"] == "verified"
    assert payload["results"]["optimization_export"] == "verified"
    assert payload["results"]["optimization_selected_candidate_id"] == "candidate-0001"
    assert payload["results"]["export_files"] > 1
    assert payload["results"]["png_files"] > 0
    assert payload["results"]["svg_files"] > 0
    assert payload["results"]["requested_figure_formats"] == ["png", "svg"]
    assert (
        payload["results"]["validation_fingerprint"]
        == payload["results"]["project_fingerprint"]
    )
    assert payload["environment"]["cryoopt_version"]
    run = load_analysis_run(run_path.read_bytes())
    manifest = verify_export_bundle(export_path)
    assert run.checksum == payload["results"]["run_checksum"]
    assert run.input.project_fingerprint == payload["results"]["project_fingerprint"]
    assert run.input.input_fingerprint == payload["results"]["scenario_fingerprint"]
    assert run.result_fingerprint == payload["results"]["result_fingerprint"]
    assert manifest.checksum == run.checksum
    assert manifest.requested_figure_formats == ("png", "svg")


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


def test_installed_smoke_helper_rejects_colliding_evidence_paths(
    tmp_path: Path,
) -> None:
    destination = tmp_path / "same.json"
    result = subprocess.run(
        [
            sys.executable,
            str(HELPER),
            "--report",
            str(destination),
            "--run-file",
            str(destination),
        ],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2
    assert "must be distinct" in result.stderr
    assert not destination.exists()
