"""Small, standard-library records for the Windows trial."""

import json
import os
import platform
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path


def write_json(path: Path, payload: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2, sort_keys=True)
        stream.write("\n")


def validate_host() -> None:
    if os.name != "nt":
        raise ValueError("Run this trial on Windows; --dry-run only plans commands")
    if sys.version_info[:2] not in {(3, 12), (3, 13)}:
        raise ValueError("Use Python 3.12 or 3.13")
    if sys.maxsize <= 2**32 or platform.machine().lower() not in {"amd64", "x86_64"}:
        raise ValueError("This trial targets Windows x64 with a 64-bit Python")
    native_hint = os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get(
        "PROCESSOR_ARCHITECTURE"
    )
    if native_hint and native_hint.lower() not in {"amd64", "x86_64"}:
        raise ValueError(
            "Windows ARM or x64 emulation is a separate, unqualified target"
        )


def revision_from(source: Path, supplied: str | None) -> str | None:
    marker = source / "SOURCE_REVISION.txt"
    revision = supplied
    if revision is None and marker.is_file():
        revision = marker.read_text(encoding="utf-8").strip()
    if revision is None and (source / ".git").exists():
        try:
            result = subprocess.run(
                ["git", "rev-parse", "--verify", "HEAD^{commit}"],
                cwd=source,
                capture_output=True,
                text=True,
            )
        except FileNotFoundError:
            return None
        if result.returncode == 0:
            revision = result.stdout.strip()
    if (
        revision is not None
        and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision) is None
    ):
        raise ValueError("Source revision must be a lowercase Git commit hash")
    return revision


def environment_for(output: Path, *, offscreen: bool) -> dict[str, str]:
    environment = os.environ.copy()
    for name in (
        "PYTHONHOME",
        "PYTHONPATH",
        "VIRTUAL_ENV",
        "QT_PLUGIN_PATH",
        "QT_QPA_PLATFORM_PLUGIN_PATH",
        "QML2_IMPORT_PATH",
        "QT_QPA_PLATFORM",
        "QTWEBENGINE_DISABLE_SANDBOX",
        "QTWEBENGINE_CHROMIUM_FLAGS",
    ):
        environment.pop(name, None)
    environment.update(
        PYTHONUTF8="1",
        PYTHONIOENCODING="utf-8",
        PYTHONNOUSERSITE="1",
        PYTHONDONTWRITEBYTECODE="1",
        PIP_DISABLE_PIP_VERSION_CHECK="1",
        MPLCONFIGDIR=str(output / "matplotlib"),
    )
    if offscreen:
        environment["QT_QPA_PLATFORM"] = "offscreen"
    return environment


def host_record() -> dict[str, object]:
    return {
        "started_utc": datetime.now(UTC).isoformat(),
        "os": platform.platform(),
        "machine": platform.machine(),
        "process_architecture": platform.machine(),
        "PROCESSOR_ARCHITECTURE": os.environ.get("PROCESSOR_ARCHITECTURE"),
        "PROCESSOR_ARCHITEW6432": os.environ.get("PROCESSOR_ARCHITEW6432"),
        "native_architecture_hint": os.environ.get("PROCESSOR_ARCHITEW6432")
        or os.environ.get("PROCESSOR_ARCHITECTURE"),
        "architecture_verification": "environment hints only; native CPU unconfirmed",
        "python": sys.version,
        "bootstrap_python": sys.executable,
    }


def write_launchers(output: Path, *, desktop: bool) -> None:
    prefix = "@echo off\r\nsetlocal\r\nset PYTHONUTF8=1\r\n"
    commands = {"cryoopt.cmd": "cryoopt"}
    if desktop:
        commands["launch-desktop.cmd"] = "cryoopt.gui.app"
    for filename, module in commands.items():
        with (output / filename).open("x", encoding="utf-8", newline="") as stream:
            stream.write(
                prefix
                + '"%~dp0environment\\Scripts\\python.exe" -m '
                + module
                + " %*\r\nexit /b %ERRORLEVEL%\r\n"
            )
    with (output / "manual-checklist.txt").open("x", encoding="utf-8") as stream:
        stream.write(
            "Windows CryoOpt manual trial\n\n"
            "Record Pass / Fail / Not tried and what happened for each item.\n"
            "Automated success does not fill in these answers.\n\n"
            "Windows version / CPU / Python / display scaling: ______________\n\n"
            "[ ] Open a supplied project with File > Open.\n"
            "[ ] Edit a load or cable count, validate and analyze.\n"
            "[ ] Check the requirements result and the numerical stage table.\n"
            "[ ] Compare two scenarios and inspect an interactive chart.\n"
            "[ ] Save As using a folder/filename with spaces and a non-ASCII letter.\n"
            "[ ] Quit, reopen that saved file and check that the edit persists.\n"
            "[ ] Compose a report, export PDF and open it.\n"
            "[ ] Open a saved optimization study and inspect candidate details.\n"
            "[ ] Inspect local recovery, cancel it once, and recover a test edit.\n"
            "[ ] Navigate with the keyboard and check display scaling.\n"
            "[ ] Quit normally with no frozen window or remaining CryoOpt process.\n\n"
            "Use fictional inputs. Review results/logs before sharing the folder.\n"
        )
