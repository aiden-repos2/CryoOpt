"""Exercise a built CryoOpt distribution in a clean virtual environment."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SMOKE_HELPER = ROOT / "tools/smoke_installed_package.py"
BENCHMARK_HELPER = ROOT / "tools/run_reference_benchmark.py"
PATTERNS = {"wheel": "*.whl", "sdist": "*.tar.gz"}


def _distribution(directory: Path, kind: str) -> Path:
    matches = sorted(directory.resolve().glob(PATTERNS[kind]))
    if len(matches) != 1:
        raise ValueError(f"expected one {kind} in {directory}, found {len(matches)}")
    return matches[0]


def _python(environment: Path) -> Path:
    relative = Path("Scripts/python.exe") if os.name == "nt" else Path("bin/python")
    return environment / relative


def _run(command: list[str], workspace: Path, environment: dict[str, str]) -> int:
    completed = subprocess.run(
        command,
        cwd=workspace,
        env=environment,
        check=False,
    )
    return completed.returncode


def _inspect_dependencies(
    python: Path, workspace: Path, environment: dict[str, str], output: Path
) -> int:
    if output.exists():
        raise ValueError("dependency report already exists")
    completed = subprocess.run(
        [str(python), "-m", "pip", "inspect", "--local"],
        cwd=workspace,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode:
        return completed.returncode
    report = json.loads(completed.stdout)
    if not isinstance(report.get("installed"), list):
        raise ValueError("pip dependency inspection is incomplete")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", "utf-8")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=tuple(PATTERNS), required=True)
    parser.add_argument("--distribution-dir", type=Path, default=ROOT / "dist")
    parser.add_argument("--smoke-report", type=Path, required=True)
    parser.add_argument("--cell-id")
    parser.add_argument("--source-revision")
    parser.add_argument("--distribution-copy-directory", type=Path)
    parser.add_argument("--dependency-report", type=Path)
    parser.add_argument("--run-file", type=Path)
    parser.add_argument("--export-bundle", type=Path)
    parser.add_argument("--benchmark-project", type=Path)
    parser.add_argument("--benchmark-report", type=Path)
    arguments = parser.parse_args()
    if (arguments.benchmark_project is None) != (arguments.benchmark_report is None):
        parser.error("benchmark project and report must be provided together")

    package = _distribution(arguments.distribution_dir, arguments.kind)
    package_digest = f"sha256:{hashlib.sha256(package.read_bytes()).hexdigest()}"
    if arguments.distribution_copy_directory is not None:
        copy_directory = arguments.distribution_copy_directory.resolve()
        copy_directory.mkdir(parents=True, exist_ok=True)
        copy_path = copy_directory / package.name
        if copy_path.exists():
            parser.error("preserved distribution already exists")
        shutil.copyfile(package, copy_path)
    smoke_report = arguments.smoke_report.resolve()
    run_file = arguments.run_file.resolve() if arguments.run_file is not None else None
    export_bundle = (
        arguments.export_bundle.resolve()
        if arguments.export_bundle is not None
        else None
    )
    benchmark_project = (
        arguments.benchmark_project.resolve()
        if arguments.benchmark_project is not None
        else None
    )
    benchmark_report = (
        arguments.benchmark_report.resolve()
        if arguments.benchmark_report is not None
        else None
    )
    dependency_report = (
        arguments.dependency_report.resolve()
        if arguments.dependency_report is not None
        else None
    )
    if benchmark_project is not None and benchmark_report is not None:
        archived_project = benchmark_report.parent / "benchmark-project.json"
        archived_project.parent.mkdir(parents=True, exist_ok=True)
        if archived_project.exists():
            parser.error("archived benchmark project already exists")
        shutil.copyfile(benchmark_project, archived_project)
    child_environment = os.environ.copy()
    for name in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        child_environment.pop(name, None)
    child_environment["PYTHONNOUSERSITE"] = "1"
    child_environment["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"

    with tempfile.TemporaryDirectory(prefix="cryoopt-distribution-") as temporary:
        workspace = Path(temporary)
        virtual_environment = workspace / "venv"
        venv.EnvBuilder(with_pip=True, symlinks=os.name != "nt").create(
            virtual_environment
        )
        python = _python(virtual_environment)
        install_status = _run(
            [str(python), "-m", "pip", "install", str(package)],
            workspace,
            child_environment,
        )
        if install_status != 0:
            return install_status
        dependency_status = _run(
            [str(python), "-m", "pip", "check"],
            workspace,
            child_environment,
        )
        if dependency_status != 0:
            return dependency_status
        if dependency_report is not None:
            inspection_status = _inspect_dependencies(
                python, workspace, child_environment, dependency_report
            )
            if inspection_status != 0:
                return inspection_status

        smoke_command = [
            str(python),
            str(SMOKE_HELPER),
            "--report",
            str(smoke_report),
            "--distribution-kind",
            arguments.kind,
            "--distribution-filename",
            package.name,
            "--distribution-sha256",
            package_digest,
        ]
        if arguments.cell_id is not None:
            smoke_command.extend(("--cell-id", arguments.cell_id))
        if arguments.source_revision is not None:
            smoke_command.extend(("--source-revision", arguments.source_revision))
        if run_file is not None:
            smoke_command.extend(("--run-file", str(run_file)))
        if export_bundle is not None:
            smoke_command.extend(("--export-bundle", str(export_bundle)))
        statuses = [_run(smoke_command, workspace, child_environment)]
        if benchmark_project is not None and benchmark_report is not None:
            statuses.append(
                _run(
                    [
                        str(python),
                        str(BENCHMARK_HELPER),
                        "--project",
                        str(benchmark_project),
                        "--output",
                        str(benchmark_report),
                        "--run-file",
                        str(benchmark_report.parent / "benchmark-run.json"),
                    ],
                    workspace,
                    child_environment,
                )
            )
    return 0 if all(status == 0 for status in statuses) else 1


if __name__ == "__main__":
    raise SystemExit(main())
