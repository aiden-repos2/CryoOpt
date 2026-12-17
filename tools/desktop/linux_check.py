"""Verify an exact source archive in the dedicated non-root Ubuntu Qt image."""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from tools.linux.run_archive import unpack_source


def desktop_command(*args: str) -> list[str]:
    # Keep dbus-launch outside the process group checked for a clean exit.
    return [
        "xvfb-run",
        "-a",
        "dbus-run-session",
        "--",
        "sh",
        "-ec",
        'openbox --sm-disable & exec "$@"',
        "cryoopt-desktop",
        *args,
    ]


def pytest_command(
    python: str, output: Path, workspace: Path, *, gui: bool
) -> list[str]:
    # Build and startup tests need an interpreter that has never loaded Qt.
    suite = ("tests/gui",) if gui else ("-p", "no:pytest-qt", "--ignore=tests/gui")
    command = [
        python,
        "-m",
        "pytest",
        "-q",
        *suite,
        "--junitxml",
        str(output / ("gui-tests.xml" if gui else "source-tests.xml")),
        "--basetemp",
        str(workspace / ("pytest-gui" if gui else "pytest")),
    ]
    return desktop_command(*command) if gui else command


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("python_version", choices=("3.12", "3.13"))
    parser.add_argument("source_revision")
    arguments = parser.parse_args()
    output = Path("/output") / f"desktop-py{arguments.python_version}"
    output.mkdir(exist_ok=False)
    python = f"/opt/py{arguments.python_version}/bin/python"
    with tempfile.TemporaryDirectory(prefix="cryoopt-desktop-source-") as temporary:
        workspace = Path(temporary)
        archive = workspace / "source.tar"
        with archive.open("wb") as stream:
            shutil.copyfileobj(sys.stdin.buffer, stream)
        source = workspace / "source"
        unpack_source(archive, source, arguments.source_revision)
        evidence = {
            "source_revision": arguments.source_revision,
            "execution_context": (
                "Ubuntu Docker; architecture is recorded by the build; "
                "Xvfb, not native desktop"
            ),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "selected_python": arguments.python_version,
            "os_release": platform.freedesktop_os_release(),
        }
        (output / "source.json").write_text(json.dumps(evidence, indent=2) + "\n")
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        commands = (
            [
                python,
                "-m",
                "pip",
                "install",
                str(source) + "[dev,desktop,desktop-dev,desktop-build]",
            ],
            [python, "-m", "pip", "check"],
            [python, "-m", "ruff", "check", "src", "tests", "tools"],
            [python, "-m", "mypy", "src", "tests", "tools"],
            desktop_command(
                python,
                "-m",
                "tools.desktop.smoke_runtime",
                "--output",
                str(output / "source-smoke"),
            ),
            # A host mount can briefly return stale listings after a directory rename.
            pytest_command(python, output, workspace, gui=False),
            pytest_command(python, output, workspace, gui=True),
            [python, "-m", "build", "--outdir", str(output / "distributions")],
            [
                python,
                "-m",
                "pip",
                "install",
                "--no-index",
                "--no-deps",
                "--force-reinstall",
                "--find-links",
                str(output / "distributions"),
                "cryoopt",
            ],
            [
                python,
                "-m",
                "tools.desktop.build",
                "--source",
                str(source),
                "--source-revision",
                arguments.source_revision,
                "--output",
                str(output / "build"),
            ],
            desktop_command(
                python,
                "-m",
                "tools.desktop.verify_bundle",
                "--bundle",
                str(output / "build/dist/CryoOpt"),
                "--output",
                str(output / "installed"),
            ),
        )
        for index, command in enumerate(commands):
            print(json.dumps({"command": command}), flush=True)
            with (output / f"step-{index}.log").open("x") as log:
                result = subprocess.run(
                    command,
                    cwd=source,
                    env=environment,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    check=False,
                )
            if result.returncode:
                print(
                    f"Step {index} failed; preserved evidence in {output}", flush=True
                )
                return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
