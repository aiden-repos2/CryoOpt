"""Verify the installed package and its output for each CI job."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tools.matrix_evidence_files import verify_benchmark, verify_export
    from tools.matrix_evidence_io import (
        JsonObject,
        MatrixEvidenceError,
        object_value,
        read_object,
        sha256,
    )
else:
    from matrix_evidence_files import verify_benchmark, verify_export
    from matrix_evidence_io import (
        JsonObject,
        MatrixEvidenceError,
        object_value,
        read_object,
        sha256,
    )

from cryoopt.contracts.export import ExportManifest
from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.export_manifest import verify_export_bundle
from cryoopt.io.run_json import load_analysis_run, read_run_bytes

DEFAULT_CELLS = tuple(
    f"{runner}-py{python_version}"
    for runner in ("ubuntu-24.04-arm64", "macos-15")
    for python_version in ("3.12", "3.13")
)
RUNNER_CONTRACTS = {
    "ubuntu-24.04": ("Linux-", {"amd64", "x86_64"}),
    "ubuntu-24.04-arm64": ("Linux-", {"aarch64", "arm64"}),
    "windows-2025": ("Windows-", {"amd64", "x86_64"}),
    "windows-11": ("Windows-", {"amd64", "x86_64"}),
}
WINDOWS_POLICY_LIMITATION = (
    "windows-2025 is supplemental Windows Server evidence, not Windows 11; "
    "Windows 11 still needs a separate test run"
)


@dataclass(frozen=True, slots=True)
class CellEvidence:
    cell_id: str
    smoke_path: Path
    benchmark_path: Path
    benchmark_project_path: Path
    benchmark_run_path: Path
    run_path: Path
    export_path: Path
    smoke: JsonObject
    benchmark: JsonObject
    benchmark_run: AnalysisRun
    run: AnalysisRun
    export: ExportManifest


def expected_cells(values: Sequence[str]) -> tuple[str, ...]:
    if len(values) < 2:
        raise MatrixEvidenceError("expected cells must contain at least two unique IDs")
    identities: set[str] = set()
    for cell_id in values:
        identity = canonical_cell_id(cell_id)
        if identity in identities:
            raise MatrixEvidenceError(f"expected cell aliases collide: {cell_id}")
        identities.add(identity)
    return tuple(values)


def canonical_cell_id(cell_id: str) -> str:
    runner, separator, python_version = cell_id.rpartition("-py")
    if not separator or _runner_contract(runner) is None:
        raise MatrixEvidenceError(f"unsupported matrix cell: {cell_id}")
    if python_version not in {"3.12", "3.13"}:
        raise MatrixEvidenceError(f"unsupported Python cell: {cell_id}")
    if runner.startswith("macOS-"):
        runner = f"macos-{runner.removeprefix('macOS-')}"
    return f"{runner}-py{python_version}"


def load_cells(root: Path) -> dict[str, CellEvidence]:
    if not root.is_dir():
        raise MatrixEvidenceError("evidence root is not a directory")
    cells: dict[str, CellEvidence] = {}
    identities: set[str] = set()
    for smoke_path in sorted(root.rglob("smoke.json")):
        smoke = read_object(smoke_path)
        cell_id = smoke.get("cell_id")
        if not isinstance(cell_id, str) or not cell_id:
            raise MatrixEvidenceError(f"{smoke_path} has no cell ID")
        identity = canonical_cell_id(cell_id)
        if identity in identities:
            raise MatrixEvidenceError(f"duplicate evidence for {cell_id}")
        identities.add(identity)
        directory = smoke_path.parent
        benchmark_path = directory / "benchmark.json"
        benchmark_project_path = directory / "benchmark-project.json"
        benchmark_run_path = directory / "benchmark-run.json"
        run_path = directory / "sealed-run.json"
        export_path = directory / "export"
        for path in (run_path, benchmark_run_path):
            if path.is_symlink() or not path.is_file():
                raise MatrixEvidenceError(f"invalid sealed run: {path}")
        cells[cell_id] = CellEvidence(
            cell_id=cell_id,
            smoke_path=smoke_path,
            benchmark_path=benchmark_path,
            benchmark_project_path=benchmark_project_path,
            benchmark_run_path=benchmark_run_path,
            run_path=run_path,
            export_path=export_path,
            smoke=smoke,
            benchmark=read_object(benchmark_path),
            benchmark_run=load_analysis_run(read_run_bytes(benchmark_run_path)),
            run=load_analysis_run(read_run_bytes(run_path)),
            export=verify_export_bundle(export_path),
        )
    return cells


def verify_cell(cell: CellEvidence, expected_benchmark_project: Path) -> str:
    runner, _, expected_python = cell.cell_id.rpartition("-py")
    contract = _runner_contract(runner)
    if contract is None:
        raise MatrixEvidenceError(f"unsupported runner: {runner}")
    platform_prefix, machines = contract
    smoke_environment = object_value(cell.smoke.get("environment"), "smoke environment")
    benchmark_environment = object_value(
        cell.benchmark.get("environment"), "benchmark environment"
    )
    run_environment = cell.run.environment.model_dump(mode="json", exclude_none=True)
    if cell.smoke.get("status") != "passed":
        raise MatrixEvidenceError(f"{cell.cell_id} smoke did not pass")
    if not str(smoke_environment.get("python_version", "")).startswith(
        expected_python + "."
    ):
        raise MatrixEvidenceError(f"{cell.cell_id} used the wrong Python version")
    if not str(smoke_environment.get("platform", "")).startswith(platform_prefix):
        raise MatrixEvidenceError(f"{cell.cell_id} used the wrong operating system")
    if str(smoke_environment.get("machine", "")).lower() not in machines:
        raise MatrixEvidenceError(f"{cell.cell_id} used the wrong architecture")
    _verify_os_release(cell.cell_id, smoke_environment)
    _require_environment(cell.cell_id, smoke_environment, run_environment)
    _require_environment(cell.cell_id, benchmark_environment, run_environment)
    _require_environment(
        cell.cell_id,
        benchmark_environment,
        cell.benchmark_run.environment.model_dump(mode="json", exclude_none=True),
    )
    version = smoke_environment.get("cryoopt_version")
    if version != cell.run.engine.package_version:
        raise MatrixEvidenceError(
            f"{cell.cell_id} package version differs from its run"
        )
    if benchmark_environment.get("cryoopt_version") != version:
        raise MatrixEvidenceError(f"{cell.cell_id} benchmark package version differs")
    if cell.benchmark_run.engine.package_version != version:
        raise MatrixEvidenceError(
            f"{cell.cell_id} benchmark run package version differs"
        )
    _verify_smoke_results(cell)
    verify_benchmark(
        cell.cell_id,
        cell.benchmark,
        cell.benchmark_project_path,
        expected_benchmark_project,
        cell.benchmark_run,
    )
    verify_export(cell.cell_id, cell.export, cell.run)
    return _verify_candidate(cell)


def _verify_os_release(cell_id: str, environment: JsonObject) -> None:
    runner, _, _ = cell_id.rpartition("-py")
    release = object_value(environment.get("os_release"), "OS release identity")
    macos_major = _macos_major(runner)
    if runner in {"ubuntu-24.04", "ubuntu-24.04-arm64"}:
        valid = release.get("id") == "ubuntu" and release.get("version_id") == "24.04"
    elif macos_major is not None:
        valid = (
            release.get("id") == "macos"
            and str(release.get("version_id", "")).split(".")[0] == macos_major
        )
    elif runner == "windows-11":
        edition = str(release.get("edition", "")).lower()
        valid = (
            release.get("id") == "windows"
            and release.get("release") == "11"
            and "server" not in edition
        )
    else:
        edition = str(release.get("edition", "")).lower()
        valid = (
            release.get("id") == "windows"
            and "server" in edition
            and "2025" in str(release.get("release", ""))
        )
    if not valid:
        raise MatrixEvidenceError(f"{cell_id} OS release does not match its cell")


def _verify_candidate(cell: CellEvidence) -> str:
    candidate = object_value(cell.smoke.get("candidate"), "candidate identity")
    distribution = object_value(candidate.get("distribution"), "distribution identity")
    revision = candidate.get("source_revision")
    filename = distribution.get("filename")
    digest = distribution.get("sha256")
    if (
        not isinstance(revision, str)
        or re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision) is None
    ):
        raise MatrixEvidenceError(f"{cell.cell_id} source revision is invalid")
    if (
        distribution.get("kind") != "wheel"
        or not isinstance(filename, str)
        or Path(filename).name != filename
        or not filename.endswith(".whl")
        or not isinstance(digest, str)
        or re.fullmatch(r"sha256:[0-9a-f]{64}", digest) is None
    ):
        raise MatrixEvidenceError(f"{cell.cell_id} distribution identity is invalid")
    archived = cell.smoke_path.parent / "distribution" / filename
    if archived.is_symlink() or not archived.is_file() or sha256(archived) != digest:
        raise MatrixEvidenceError(f"{cell.cell_id} archived distribution differs")
    return revision


def _require_environment(
    cell_id: str, recorded: JsonObject, expected: JsonObject
) -> None:
    for key, value in expected.items():
        if recorded.get(key) != value:
            raise MatrixEvidenceError(f"{cell_id} {key} environment evidence differs")


def _verify_smoke_results(cell: CellEvidence) -> None:
    results = object_value(cell.smoke.get("results"), "smoke results")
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
        raise MatrixEvidenceError(f"{cell.cell_id} smoke workflow result differs")
    if results.get("run_checksum") != cell.run.checksum:
        raise MatrixEvidenceError(f"{cell.cell_id} smoke run identity differs")
    if results.get("export_artifact_hash") != cell.run.checksum:
        raise MatrixEvidenceError(f"{cell.cell_id} smoke export identity differs")
    expected_fingerprints = {
        "project_fingerprint": cell.run.input.project_fingerprint,
        "scenario_fingerprint": cell.run.input.input_fingerprint,
        "result_fingerprint": cell.run.result_fingerprint,
        "validation_fingerprint": cell.run.input.project_fingerprint,
    }
    if any(results.get(key) != value for key, value in expected_fingerprints.items()):
        raise MatrixEvidenceError(f"{cell.cell_id} smoke fingerprints differ")
    if results.get("requested_figure_formats") != ["png", "svg"]:
        raise MatrixEvidenceError(f"{cell.cell_id} did not request PNG and SVG")


def cell_summary(cell: CellEvidence) -> JsonObject:
    candidate = object_value(cell.smoke["candidate"], "candidate identity")
    return {
        "benchmark_sha256": sha256(cell.benchmark_path),
        "benchmark_project_sha256": sha256(cell.benchmark_project_path),
        "benchmark_result_fingerprint": cell.benchmark["result_fingerprint"],
        "benchmark_run_checksum": cell.benchmark_run.checksum,
        "benchmark_run_file_sha256": sha256(cell.benchmark_run_path),
        "cell_id": cell.cell_id,
        "distribution": candidate["distribution"],
        "environment": cell.smoke["environment"],
        "export_manifest_sha256": sha256(cell.export_path / "manifest.json"),
        "result_fingerprint": cell.run.result_fingerprint,
        "run_checksum": cell.run.checksum,
        "run_file_sha256": sha256(cell.run_path),
        "smoke_sha256": sha256(cell.smoke_path),
        "platform_policy_status": (
            "non_qualifying"
            if cell.cell_id.startswith("windows-2025-")
            else "qualifying"
        ),
    }


def _runner_contract(runner: str) -> tuple[str, set[str]] | None:
    contract = RUNNER_CONTRACTS.get(runner)
    if contract is not None:
        return contract
    return ("macOS-", {"aarch64", "arm64"}) if _macos_major(runner) else None


def _macos_major(runner: str) -> str | None:
    match = re.fullmatch(r"(?:macos|macOS)-([0-9]+)", runner)
    if match is None:
        return None
    major = match.group(1)
    return major if int(major) >= 14 and major == str(int(major)) else None
