"""Verify benchmark and export evidence bound to a sealed analysis run."""

import math
import re
import statistics
from pathlib import Path
from typing import TYPE_CHECKING, TypeGuard

if TYPE_CHECKING:
    from tools.matrix_evidence_io import (
        JsonObject,
        MatrixEvidenceError,
        object_value,
        sha256,
    )
else:
    from matrix_evidence_io import (
        JsonObject,
        MatrixEvidenceError,
        object_value,
        sha256,
    )

from cryoopt.contracts.export import ExportManifest
from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.project_json import read_system_project


def verify_benchmark(
    cell_id: str,
    report: JsonObject,
    project: Path,
    canonical_project: Path,
    run: AnalysisRun,
) -> None:
    durations = report.get("durations_s")
    fingerprints = report.get("result_fingerprints")
    if (
        report.get("benchmark_schema_version") != 2
        or project.is_symlink()
        or not project.is_file()
        or report.get("project_sha256") != sha256(project)
        or report.get("project_sha256") != sha256(canonical_project)
        or report.get("project") != "project.json"
        or report.get("scenario_id") != "reference-200-paths"
        or any(
            re.fullmatch(r"sha256:[0-9a-f]{64}", str(report.get(field))) is None
            for field in (
                "project_sha256",
                "project_fingerprint",
                "scenario_fingerprint",
                "result_fingerprint",
            )
        )
        or report.get("passed") is not True
        or report.get("stage_count") != 10
        or report.get("load_path_count") != 200
        or report.get("repetitions") != 5
        or report.get("threshold_s") != 5.0
        or not isinstance(durations, list)
        or len(durations) != 5
        or not all(_finite_number(item) and item >= 0 for item in durations)
        or not isinstance(fingerprints, list)
        or len(fingerprints) != 5
        or set(fingerprints) != {report.get("result_fingerprint")}
        or not _finite_number(report.get("median_s"))
        or report.get("median_s") != statistics.median(durations)
        or report["median_s"] >= report["threshold_s"]
    ):
        raise MatrixEvidenceError(f"{cell_id} benchmark evidence is invalid")
    if read_system_project(project) != run.input.source_project_snapshot:
        raise MatrixEvidenceError(
            f"{cell_id} benchmark source project differs from archived input"
        )
    expected = {
        "run_checksum": run.checksum,
        "project_sha256": run.input.source_checksum,
        "project_fingerprint": run.input.project_fingerprint,
        "scenario_id": run.input.scenario_id,
        "scenario_fingerprint": run.input.input_fingerprint,
        "result_fingerprint": run.result_fingerprint,
        "stage_count": len(run.stage_balances),
        "load_path_count": len(run.contributions),
    }
    if any(report.get(key) != value for key, value in expected.items()) or (
        run.diagnostics or run.status.calculation_status.value != "complete"
    ):
        raise MatrixEvidenceError(f"{cell_id} benchmark run differs from its report")


def verify_export(cell_id: str, manifest: ExportManifest, run: AnalysisRun) -> None:
    if (
        manifest.artifact_type.value != "analysis_run"
        or manifest.checksum != run.checksum
        or manifest.project_id != run.input.project_id
        or manifest.project_fingerprint != run.input.project_fingerprint
        or manifest.scenario_id != run.input.scenario_id
        or manifest.scenario_fingerprint != run.input.input_fingerprint
        or manifest.result_fingerprint != run.result_fingerprint
        or manifest.requested_figure_formats != ("png", "svg")
    ):
        raise MatrixEvidenceError(f"{cell_id} export identity differs")
    suffixes = {Path(item.filename).suffix for item in manifest.files}
    if not {".png", ".svg"} <= suffixes:
        raise MatrixEvidenceError(f"{cell_id} export figures are incomplete")
    if manifest.environment.python_version != run.environment.python_version:
        raise MatrixEvidenceError(f"{cell_id} export Python environment differs")
    if manifest.environment.platform != run.environment.platform:
        raise MatrixEvidenceError(f"{cell_id} export platform differs")
    if manifest.exporter.package_version != run.engine.package_version:
        raise MatrixEvidenceError(f"{cell_id} exporter package version differs")
    if (
        not set(run.environment.dependencies) <= set(manifest.environment.dependencies)
        or manifest.environment.locale != run.environment.locale
    ):
        raise MatrixEvidenceError(f"{cell_id} export dependencies or locale differ")


def verify_smoke_results(cell_id: str, smoke: JsonObject, run: AnalysisRun) -> None:
    results = object_value(smoke.get("results"), "smoke results")
    required = {
        "analyze": "complete",
        "api_analyze": "complete",
        "api_validate": "valid",
        "compare": "complete",
        "optimization_api": "complete",
        "optimization_cli": "complete",
        "optimization_evaluated_count": 1,
        "optimization_export": "verified",
        "optimization_reopen": "verified",
        "optimization_selected_candidate_id": "candidate-0001",
        "validate": "valid",
    }
    if any(results.get(key) != value for key, value in required.items()):
        raise MatrixEvidenceError(f"{cell_id} smoke workflow result differs")
    if results.get("run_checksum") != run.checksum:
        raise MatrixEvidenceError(f"{cell_id} smoke run identity differs")
    if results.get("export_checksum") != run.checksum:
        raise MatrixEvidenceError(f"{cell_id} smoke export identity differs")
    expected_fingerprints = {
        "project_fingerprint": run.input.project_fingerprint,
        "scenario_fingerprint": run.input.input_fingerprint,
        "result_fingerprint": run.result_fingerprint,
        "validation_fingerprint": run.input.project_fingerprint,
    }
    if any(results.get(key) != value for key, value in expected_fingerprints.items()):
        raise MatrixEvidenceError(f"{cell_id} smoke fingerprints differ")
    if results.get("requested_figure_formats") != ["png", "svg"]:
        raise MatrixEvidenceError(f"{cell_id} did not request PNG and SVG")


def _finite_number(value: object) -> TypeGuard[int | float]:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


__all__ = ["verify_benchmark", "verify_export", "verify_smoke_results"]
