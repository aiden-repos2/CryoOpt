"""Verify explicit recovery across two isolated frozen diagnostic processes."""

import argparse
import os
import shutil
import signal
import subprocess
import tempfile
import time
from contextlib import suppress
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from tools.desktop.build_inventory import bundle_inventory, file_hash, write_json
from tools.desktop.recovery_records import (
    ABRUPT_EXIT,
    CASES,
    RecoveryRequest,
    check_source,
    setup_case,
    verify_ready,
)
from tools.desktop.recovery_results import verify_recovered
from tools.desktop.verify_bundle import bundle_executable, isolated_environment


@dataclass(frozen=True)
class PhaseExit:
    pid: int
    returncode: int
    timed_out: bool = False


def _wait_group_exit(process: subprocess.Popen[bytes], timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while True:
        process.poll()
        try:
            os.killpg(process.pid, 0)
        except ProcessLookupError:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.02)


def _stop_group(process: subprocess.Popen[bytes]) -> None:
    for action in (signal.SIGTERM, signal.SIGKILL):
        with suppress(ProcessLookupError):
            os.killpg(process.pid, action)
        if _wait_group_exit(process, timeout=5):
            return
    raise RuntimeError("Owned diagnostic process group did not exit after termination")


def run_phase(
    executable: Path,
    request: RecoveryRequest,
    phase: Literal["prepare", "recover"],
    workspace: Path,
    qt_platform: str | None,
    log_path: Path,
    *,
    timeout: float = 90,
) -> PhaseExit:
    command = [
        str(executable),
        "--bundle-recovery-check",
        "--phase",
        phase,
        "--directory",
        str(request.directory),
        "--token",
        request.token,
    ]
    write_json(log_path.with_suffix(".command.json"), command)
    with log_path.open("xb") as log:
        process = subprocess.Popen(
            command,
            cwd=workspace,
            env=isolated_environment(workspace, qt_platform),
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        timed_out = False
        try:
            status = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            _stop_group(process)
            status = process.wait(timeout=5)
        finally:
            # Only this newly created process group can contain diagnostic children.
            _stop_group(process)
    return PhaseExit(process.pid, status, timed_out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--qt-platform", help="Use offscreen only for labeled widget checks"
    )
    arguments = parser.parse_args(argv)
    if os.name != "posix":
        parser.error("isolated recovery verification currently supports macOS/Linux")
    if arguments.output.is_symlink():
        parser.error("output must not be a symbolic link")
    bundle, output = arguments.bundle.resolve(), arguments.output.absolute()
    bundle_executable(bundle)
    inventory = bundle_inventory(bundle)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "tested-bundle.json", inventory)
    cases: list[dict[str, object]] = []
    report: dict[str, object] = {
        "status": "failed",
        "cases": cases,
        "scope": (
            "Abrupt exit after a completed recovery write, then explicit recovery/save"
        ),
        "limits": (
            "Not power loss, mid-write interruption or native "
            "assistive-technology acceptance"
        ),
    }
    requests: list[RecoveryRequest] = []
    with tempfile.TemporaryDirectory(prefix="cryoopt-recovery-install-") as temporary:
        workspace = Path(temporary)
        installed = workspace / bundle.name
        try:
            shutil.copytree(bundle, installed, symlinks=True)
            if bundle_inventory(installed) != inventory:
                raise ValueError(
                    "Installed recovery-check copy differs from its bundle"
                )
            report["installed_copy_matches"] = True
            executable = bundle_executable(installed)
            for case in CASES:
                request = setup_case(output / case, case)
                requests.append(request)
                record: dict[str, object] = {"case": case, "status": "failed"}
                cases.append(record)
                prepared_exit = run_phase(
                    executable,
                    request,
                    "prepare",
                    workspace,
                    arguments.qt_platform,
                    output / f"{case}-prepare.log",
                )
                record["prepare_process"] = asdict(prepared_exit)
                if prepared_exit.timed_out or prepared_exit.returncode != ABRUPT_EXIT:
                    raise ValueError(
                        "Preparation did not reach its dedicated abrupt exit"
                    )
                prepared = verify_ready(request, frozen=True, pid=prepared_exit.pid)
                if bundle_inventory(installed) != inventory:
                    raise ValueError("Installed bundle changed during preparation")
                record["prepared_hash"] = file_hash(request.directory / "prepared.json")
                recovered_exit = run_phase(
                    executable,
                    request,
                    "recover",
                    workspace,
                    arguments.qt_platform,
                    output / f"{case}-recover.log",
                )
                record["recover_process"] = asdict(recovered_exit)
                if recovered_exit.timed_out or recovered_exit.returncode != 0:
                    raise ValueError(
                        "Restarted recovery process did not finish successfully"
                    )
                verify_recovered(
                    request,
                    prepared,
                    frozen=True,
                    pid=recovered_exit.pid,
                    qt_platform=arguments.qt_platform,
                )
                if bundle_inventory(installed) != inventory:
                    raise ValueError("Installed bundle changed during recovery")
                record.update(
                    status="passed",
                    source_unchanged=True,
                    recovered_hash=file_hash(request.directory / "recovered.json"),
                    saved_hash=file_hash(request.destination),
                )
            if bundle_inventory(installed) != inventory:
                raise ValueError(
                    "Installed bundle changed during recovery verification"
                )
            report["installed_copy_unchanged"] = True
            report["status"] = "passed"
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            report["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            try:
                for request in requests:
                    check_source(request)
                report["original_projects_unchanged"] = True
                unchanged = bundle_inventory(bundle) == inventory
                report["original_bundle_unchanged"] = unchanged
                if not unchanged:
                    raise ValueError("Original bundle changed during verification")
            except (OSError, ValueError) as exc:
                report.update(status="failed", error=f"Final preservation check: {exc}")
    report["temporary_install_cleaned"] = not workspace.exists()
    write_json(output / "verification.json", report)
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
