"""Installed-package API, CLI, persistence, and export smoke workflow."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

type JsonObject = dict[str, Any]


class SmokeFailure(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class WorkflowPaths:
    project: Path
    validation: Path
    run: Path
    diff: Path
    export: Path

    @classmethod
    def from_workspace(cls, workspace: Path) -> "WorkflowPaths":
        return cls(
            project=workspace / "project.json",
            validation=workspace / "validation.json",
            run=workspace / "run.json",
            diff=workspace / "diff.json",
            export=workspace / "export",
        )

    def expected_outputs(self) -> set[Path]:
        return {
            self.project,
            self.validation,
            self.run,
            self.diff,
            self.export,
            self.project.parent / "optimization",
        }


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


def _run_python_api(project: Path, scenario_id: str) -> JsonObject:
    from cryoopt import (
        AnalysisRun,
        analyze_project_bytes,
        validate_project_bytes,
    )

    project_bytes = project.read_bytes()
    api_validation = validate_project_bytes(project_bytes)
    _require(api_validation.status.value == "valid", "Python API validation failed")
    api_analysis = analyze_project_bytes(project_bytes, scenario_id=scenario_id)
    if not isinstance(api_analysis, AnalysisRun):
        raise SmokeFailure("Python API analysis failed")
    _require(
        api_analysis.status.calculation_status.value == "complete",
        "Python API analysis was not complete",
    )
    return {
        "api_analyze": api_analysis.status.calculation_status.value,
        "api_validate": api_validation.status.value,
        "project_fingerprint": api_analysis.input.project_fingerprint,
        "result_fingerprint": api_analysis.result_fingerprint,
        "scenario_fingerprint": api_analysis.input.input_fingerprint,
        "validation_fingerprint": api_validation.input_fingerprint,
    }


def _run_analysis(
    paths: WorkflowPaths, scenario_id: str, api: JsonObject
) -> tuple[JsonObject, JsonObject]:
    validation = _run_cli(
        "validate",
        (str(paths.project), "--output", str(paths.validation), "--compact"),
    )
    _require(validation.get("status") == "valid", "validation was not valid")
    _require_file(paths.validation, validation)

    analysis = _run_cli(
        "analyze",
        (
            str(paths.project),
            "--scenario",
            scenario_id,
            "--output",
            str(paths.run),
            "--compact",
        ),
    )
    _require(analysis.get("run_schema_version") == 1, "analysis schema mismatch")
    _require_file(paths.run, analysis)
    _require(
        api["result_fingerprint"] == analysis.get("result_fingerprint"),
        "Python API and CLI result fingerprints differ",
    )
    project_fingerprint = analysis.get("input", {}).get("project_fingerprint")
    scenario_fingerprint = analysis.get("input", {}).get("input_fingerprint")
    _require(
        api["project_fingerprint"] == project_fingerprint
        and api["scenario_fingerprint"] == scenario_fingerprint,
        "Python API and CLI input fingerprints differ",
    )
    _require(
        api["validation_fingerprint"]
        == validation.get("input_fingerprint")
        == project_fingerprint,
        "validation, API, and analysis project fingerprints differ",
    )
    return validation, analysis


def _run_diff(paths: WorkflowPaths, baseline_id: str, candidate_id: str) -> JsonObject:
    diff = _run_cli(
        "compare",
        (
            str(paths.project),
            "--baseline",
            baseline_id,
            "--scenario",
            baseline_id,
            "--scenario",
            candidate_id,
            "--output",
            str(paths.diff),
            "--compact",
        ),
    )
    _require(
        diff.get("comparison_status") == "complete",
        "scenario diff was not complete",
    )
    _require_file(paths.diff, diff)
    return diff


def _run_export(paths: WorkflowPaths, preserve_png: bool) -> JsonObject:
    from cryoopt import verify_export_bundle

    figure_formats = ("png", "svg") if preserve_png else ("svg",)
    manifest = _run_cli(
        "export",
        (
            str(paths.run),
            "--output",
            str(paths.export),
            "--figures",
            "both" if preserve_png else "svg",
        ),
    )
    _require(manifest.get("artifact_type") == "analysis_run", "wrong export type")
    _require_file(paths.export / "manifest.json", manifest)
    entries = manifest.get("files")
    if not isinstance(entries, list):
        raise SmokeFailure("export manifest files are missing")
    expected_files = {"manifest.json", *(str(item["filename"]) for item in entries)}
    actual_files = {item.name for item in paths.export.iterdir()}
    _require(actual_files == expected_files, "export bundle contents differ")
    svg_files = {name for name in actual_files if name.endswith(".svg")}
    png_files = {name for name in actual_files if name.endswith(".png")}
    _require(bool(svg_files), "export bundle does not contain an SVG figure")
    if preserve_png:
        _require(bool(png_files), "evidence bundle does not contain a PNG figure")
    verified = verify_export_bundle(paths.export)
    _require(
        verified.checksum == manifest.get("artifact_hash"),
        "public bundle verification returned a different file",
    )
    return {
        "export_checksum": manifest["artifact_hash"],
        "export_files": len(expected_files),
        "png_files": len(png_files),
        "requested_figure_formats": list(figure_formats),
        "svg_files": len(svg_files),
    }


def _exercise(
    workspace: Path,
    *,
    run_file: Path | None,
    export_bundle: Path | None,
) -> JsonObject:
    from installed_optimization_smoke import run_optimization_smoke

    paths = WorkflowPaths.from_workspace(workspace)
    baseline_id, candidate_id = _materialize_project(paths.project)
    api = _run_python_api(paths.project, baseline_id)
    validation, analysis = _run_analysis(paths, baseline_id, api)
    diff = _run_diff(paths, baseline_id, candidate_id)
    export = _run_export(paths, preserve_png=export_bundle is not None)
    optimization = run_optimization_smoke(workspace / "optimization")

    _require(
        set(workspace.iterdir()) == paths.expected_outputs(),
        "unexpected smoke file",
    )
    _preserve_evidence(
        paths.run,
        paths.export,
        run_file=run_file,
        export_bundle=export_bundle,
    )
    return {
        **api,
        **export,
        **optimization,
        "analyze": analysis["status"]["calculation_status"],
        "compare": diff["comparison_status"],
        "run_checksum": analysis["artifact_hash"],
        "validate": validation["status"],
    }


def _preserve_evidence(
    run_path: Path,
    export_path: Path,
    *,
    run_file: Path | None,
    export_bundle: Path | None,
) -> None:
    for destination in (run_file, export_bundle):
        if destination is not None and destination.exists():
            raise SmokeFailure(f"evidence destination already exists: {destination}")
    if run_file is not None:
        run_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(run_path, run_file)
    if export_bundle is not None:
        export_bundle.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(export_path, export_bundle)


def run_installed_smoke(
    *, run_file: Path | None, export_bundle: Path | None
) -> JsonObject:
    original = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="cryoopt-installed-smoke-") as temporary:
        try:
            os.chdir(temporary)
            return _exercise(
                Path(temporary),
                run_file=run_file,
                export_bundle=export_bundle,
            )
        finally:
            os.chdir(original)


__all__ = ["JsonObject", "SmokeFailure", "run_installed_smoke"]
