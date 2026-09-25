"""Builders for strict matrix-evidence integration tests."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from cryoopt.application.analyze_project import analyze_project_file
from cryoopt.application.export_result import export_result_file
from cryoopt.contracts.run import AnalysisRun, RunEnvironment
from cryoopt.io.export_manifest import export_manifest_json
from cryoopt.io.run_integrity import seal_analysis_run
from cryoopt.io.run_json import write_analysis_run
from tests.reproducibility_support import sealed_run

ROOT = Path(__file__).parents[1]
TOOL = ROOT / "tools/aggregate_matrix_evidence.py"


def _cell_run(cell_id: str, environment: RunEnvironment) -> AnalysisRun:
    source = sealed_run(0)
    return seal_analysis_run(
        source.model_copy(
            update={"run_id": f"run-{cell_id.lower()}", "environment": environment}
        )
    )


def write_cell(
    root: Path,
    cell_id: str,
    *,
    python_version: str,
    platform_name: str,
    machine: str,
    os_release: dict[str, str],
) -> None:
    directory = root / cell_id
    directory.mkdir(parents=True)
    environment = RunEnvironment(
        python_version=python_version,
        platform=platform_name,
        dependencies=("numpy==2.1", "pydantic==2.10", "scipy==1.15"),
        locale="C",
    )
    run = _cell_run(cell_id, environment)
    run_path = directory / "sealed-run.json"
    write_analysis_run(run_path, run)
    manifest = export_result_file(
        run_path, directory / "export", figure_formats=("png", "svg")
    ).model_copy(update={"environment": environment})
    (directory / "export/manifest.json").write_bytes(export_manifest_json(manifest))

    wheel_name = f"cryoopt-{cell_id}.whl"
    wheel_bytes = f"wheel:{cell_id}".encode()
    distribution = directory / "distribution" / wheel_name
    distribution.parent.mkdir()
    distribution.write_bytes(wheel_bytes)
    distribution_sha256 = f"sha256:{hashlib.sha256(wheel_bytes).hexdigest()}"
    recorded_environment = {
        "cryoopt_version": run.engine.package_version,
        "machine": machine,
        "os_release": os_release,
        **environment.model_dump(mode="json", exclude_none=True),
    }
    smoke = {
        "candidate": {
            "distribution": {
                "filename": wheel_name,
                "kind": "wheel",
                "sha256": distribution_sha256,
            },
            "source_revision": "a" * 40,
        },
        "cell_id": cell_id,
        "environment": recorded_environment,
        "results": {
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
            "export_checksum": manifest.checksum,
            "project_fingerprint": run.input.project_fingerprint,
            "requested_figure_formats": ["png", "svg"],
            "result_fingerprint": run.result_fingerprint,
            "run_checksum": run.checksum,
            "scenario_fingerprint": run.input.input_fingerprint,
            "validation_fingerprint": run.input.project_fingerprint,
            "validate": "valid",
        },
        "status": "passed",
    }
    benchmark_environment = {
        "cryoopt_version": run.engine.package_version,
        **environment.model_dump(mode="json", exclude_none=True),
    }
    benchmark_project = directory / "benchmark-project.json"
    canonical = ROOT / "examples/performance/reference_10_stage_200_paths/project.json"
    benchmark_project.write_bytes(canonical.read_bytes())
    project_sha256 = f"sha256:{hashlib.sha256(canonical.read_bytes()).hexdigest()}"
    outcome = analyze_project_file(canonical, scenario_id="reference-200-paths")
    assert isinstance(outcome, AnalysisRun)
    benchmark_run = seal_analysis_run(
        outcome.model_copy(
            update={
                "run_id": f"benchmark-{cell_id.lower()}",
                "environment": environment,
            }
        )
    )
    write_analysis_run(directory / "benchmark-run.json", benchmark_run)
    benchmark = {
        "benchmark_schema_version": 2,
        "durations_s": [0.1] * 5,
        "environment": benchmark_environment,
        "load_path_count": 200,
        "median_s": 0.1,
        "passed": True,
        "project": "project.json",
        "project_fingerprint": benchmark_run.input.project_fingerprint,
        "project_sha256": project_sha256,
        "repetitions": 5,
        "result_fingerprint": benchmark_run.result_fingerprint,
        "result_fingerprints": [benchmark_run.result_fingerprint] * 5,
        "run_checksum": benchmark_run.checksum,
        "scenario_fingerprint": benchmark_run.input.input_fingerprint,
        "scenario_id": "reference-200-paths",
        "stage_count": 10,
        "threshold_s": 5.0,
    }
    (directory / "smoke.json").write_text(json.dumps(smoke), encoding="utf-8")
    (directory / "benchmark.json").write_text(json.dumps(benchmark), encoding="utf-8")


def run_tool(
    root: Path,
    output: Path,
    reports: Path,
    expected_cells: tuple[str, ...] | None,
) -> subprocess.CompletedProcess[str]:
    command = [
        sys.executable,
        str(TOOL),
        "--evidence-root",
        str(root),
        "--output",
        str(output),
        "--reports-directory",
        str(reports),
        "--expected-source-revision",
        "a" * 40,
        "--expected-benchmark-project",
        str(ROOT / "examples/performance/reference_10_stage_200_paths/project.json"),
    ]
    for cell_id in expected_cells or ():
        command.extend(("--expected-cell", cell_id))
    return subprocess.run(
        command,
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


__all__ = ["run_tool", "write_cell"]
