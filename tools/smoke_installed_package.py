"""Exercise an installed CryoOpt package without checkout project data."""

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path
from typing import Any

type JsonObject = dict[str, Any]


class SmokeFailure(RuntimeError):
    pass


def _run_cli(name: str, arguments: Sequence[str]) -> JsonObject:
    completed = subprocess.run(
        [sys.executable, "-m", "cryoopt", name, *arguments],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise SmokeFailure(f"{name} exited with {completed.returncode}")
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise SmokeFailure(f"{name} did not emit JSON") from exc
    if not isinstance(payload, dict):
        raise SmokeFailure(f"{name} emitted a non-object JSON value")
    return payload


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeFailure(message)


def _require_file(path: Path, payload: JsonObject) -> None:
    _require(path.is_file(), f"missing file: {path.name}")
    persisted = json.loads(path.read_text(encoding="utf-8"))
    _require(persisted == payload, f"file differs from stdout: {path.name}")


def _materialize_project(path: Path) -> tuple[str, str]:
    from cryoopt.application.reference_projects import load_reference_project
    from cryoopt.io.project_json import canonical_project_json

    project = load_reference_project()
    scenarios = project.scenarios
    if len(scenarios) == 1:
        baseline = scenarios[0]
        candidate = baseline.model_copy(
            update={
                "scenario_id": "installed-smoke-candidate",
                "name": "Installed smoke candidate",
                "description": "Synthetic installed-package smoke scenario.",
            }
        )
        project = project.model_copy(update={"scenarios": (*scenarios, candidate)})
        scenarios = project.scenarios
    path.write_bytes(canonical_project_json(project))
    return scenarios[0].scenario_id, scenarios[1].scenario_id


def _exercise(workspace: Path) -> JsonObject:
    from cryoopt import (
        AnalysisRun,
        analyze_project_bytes,
        validate_project_bytes,
        verify_export_bundle,
    )

    project_path = workspace / "project.json"
    validation_path = workspace / "validation.json"
    run_path = workspace / "run.json"
    diff_path = workspace / "diff.json"
    export_path = workspace / "export"
    baseline_id, candidate_id = _materialize_project(project_path)

    project_bytes = project_path.read_bytes()
    api_validation = validate_project_bytes(project_bytes)
    _require(api_validation.status.value == "valid", "Python API validation failed")
    api_analysis = analyze_project_bytes(project_bytes, scenario_id=baseline_id)
    if not isinstance(api_analysis, AnalysisRun):
        raise SmokeFailure("Python API analysis failed")
    _require(
        api_analysis.status.calculation_status.value == "complete",
        "Python API analysis was not complete",
    )

    validation = _run_cli(
        "validate",
        (str(project_path), "--output", str(validation_path), "--compact"),
    )
    _require(validation.get("status") == "valid", "validation was not valid")
    _require_file(validation_path, validation)

    analysis = _run_cli(
        "analyze",
        (
            str(project_path),
            "--scenario",
            baseline_id,
            "--output",
            str(run_path),
            "--compact",
        ),
    )
    _require(analysis.get("run_schema_version") == 1, "analysis schema mismatch")
    _require_file(run_path, analysis)

    diff = _run_cli(
        "compare",
        (
            str(project_path),
            "--baseline",
            baseline_id,
            "--scenario",
            baseline_id,
            "--scenario",
            candidate_id,
            "--output",
            str(diff_path),
            "--compact",
        ),
    )
    _require(
        diff.get("comparison_status") == "complete",
        "scenario diff was not complete",
    )
    _require_file(diff_path, diff)

    manifest = _run_cli(
        "export",
        (str(run_path), "--output", str(export_path), "--figures", "svg"),
    )
    _require(manifest.get("artifact_type") == "analysis_run", "wrong export type")
    _require_file(export_path / "manifest.json", manifest)
    entries = manifest.get("files")
    if not isinstance(entries, list):
        raise SmokeFailure("export manifest files are missing")
    expected_files = {"manifest.json"}
    expected_files.update(str(item["filename"]) for item in entries)
    actual_files = {item.name for item in export_path.iterdir()}
    _require(actual_files == expected_files, "export bundle contents differ")
    svg_files = {name for name in actual_files if name.endswith(".svg")}
    _require(bool(svg_files), "export bundle does not contain an SVG figure")
    verified = verify_export_bundle(export_path)
    _require(
        verified.checksum == manifest.get("artifact_hash"),
        "public bundle verification returned a different file",
    )

    expected_workspace = {
        project_path,
        validation_path,
        run_path,
        diff_path,
        export_path,
    }
    _require(
        set(workspace.iterdir()) == expected_workspace,
        "unexpected smoke file",
    )
    return {
        "analyze": analysis["status"]["calculation_status"],
        "api_analyze": api_analysis.status.calculation_status.value,
        "api_validate": api_validation.status.value,
        "compare": diff["comparison_status"],
        "export_files": len(expected_files),
        "svg_files": len(svg_files),
        "validate": validation["status"],
    }


def _run_in_temporary_directory() -> JsonObject:
    original = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="cryoopt-installed-smoke-") as temporary:
        try:
            os.chdir(temporary)
            results = _exercise(Path(temporary))
        finally:
            os.chdir(original)
    return results


def _emit(payload: JsonObject, report_path: Path | None) -> None:
    text = json.dumps(payload, sort_keys=True) + "\n"
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(text, encoding="utf-8")
    print(text, end="")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    arguments = parser.parse_args(argv)
    environment = {
        "cryoopt_version": "unavailable",
        "machine": platform.machine(),
        "platform": platform.platform(),
        "python_version": platform.python_version(),
    }
    try:
        environment["cryoopt_version"] = version("cryoopt")
        results = _run_in_temporary_directory()
    except Exception as exc:  # The smoke boundary must report every failure as JSON.
        _emit(
            {
                "environment": environment,
                "error": type(exc).__name__,
                "message": str(exc),
                "status": "failed",
            },
            arguments.report,
        )
        return 1
    _emit(
        {"environment": environment, "results": results, "status": "passed"},
        arguments.report,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
