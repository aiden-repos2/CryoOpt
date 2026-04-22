"""Exercise a built CryoOpt distribution in a clean virtual environment."""

import argparse
import os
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=tuple(PATTERNS), required=True)
    parser.add_argument("--distribution-dir", type=Path, default=ROOT / "dist")
    parser.add_argument("--smoke-report", type=Path, required=True)
    parser.add_argument("--benchmark-project", type=Path)
    parser.add_argument("--benchmark-report", type=Path)
    arguments = parser.parse_args()
    if (arguments.benchmark_project is None) != (arguments.benchmark_report is None):
        parser.error("benchmark project and report must be provided together")

    package = _distribution(arguments.distribution_dir, arguments.kind)
    smoke_report = arguments.smoke_report.resolve()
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
    child_environment = os.environ.copy()
    for name in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        child_environment.pop(name, None)
    child_environment["PYTHONNOUSERSITE"] = "1"
    child_environment["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"

    with tempfile.TemporaryDirectory(prefix="cryoopt-distribution-") as temporary:
        workspace = Path(temporary)
        virtual_environment = workspace / "venv"
        venv.EnvBuilder(with_pip=True).create(virtual_environment)
        python = _python(virtual_environment)
        install_status = _run(
            [str(python), "-m", "pip", "install", str(package)],
            workspace,
            child_environment,
        )
        if install_status != 0:
            return install_status

        statuses = [
            _run(
                [str(python), str(SMOKE_HELPER), "--report", str(smoke_report)],
                workspace,
                child_environment,
            )
        ]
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
                    ],
                    workspace,
                    child_environment,
                )
            )
        statuses.append(
            _run(
                [str(python), "-m", "pip", "check"],
                workspace,
                child_environment,
            )
        )
    return 0 if all(status == 0 for status in statuses) else 1


if __name__ == "__main__":
    raise SystemExit(main())
