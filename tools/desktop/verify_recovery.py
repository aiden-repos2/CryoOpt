"""Verify explicit recovery across two isolated frozen diagnostic processes."""

import argparse
import os
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from tools.desktop.build_inventory import bundle_inventory, file_hash, write_json
from tools.desktop.process_groups import ProcessExit as PhaseExit
from tools.desktop.process_groups import run_owned_process
from tools.desktop.process_groups import stop_group as _stop_group
from tools.desktop.process_groups import wait_group_exit as _wait_group_exit
from tools.desktop.recovery_records import (
    ABRUPT_EXIT,
    CASES,
    RecoveryRequest,
    check_source,
    setup_case,
    verify_ready,
)
from tools.desktop.recovery_results import verify_recovered
from tools.desktop.verification_workspace import (
    create_workspace,
    finish_workspace,
    record_failure,
)
from tools.desktop.verify_bundle import bundle_executable, isolated_environment

__all__ = ["PhaseExit", "_stop_group", "_wait_group_exit", "main", "run_phase"]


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
    outcome = run_owned_process(
        command,
        workspace,
        isolated_environment(workspace, qt_platform),
        log_path,
        timeout=timeout,
    )
    if not outcome.timed_out and not outcome.group_exited_without_cleanup:
        raise RuntimeError(
            "Recovery process left surviving helpers after launcher exit"
        )
    return outcome


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--qt-platform", help="Use offscreen only for labeled widget checks"
    )
    arguments = parser.parse_args(argv)
    if os.name not in {"posix", "nt"}:
        parser.error("isolated recovery verification requires macOS, Linux or Windows")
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
    workspace = create_workspace(output, "cryoopt-recovery-install-", report)
    installed = workspace / bundle.name
    try:
        shutil.copytree(bundle, installed, symlinks=True)
        if bundle_inventory(installed) != inventory:
            raise ValueError("Installed recovery-check copy differs from its bundle")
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
            if (
                prepared_exit.timed_out
                or prepared_exit.returncode != ABRUPT_EXIT
                or not prepared_exit.group_exited_without_cleanup
            ):
                raise ValueError("Preparation did not reach its dedicated abrupt exit")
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
            if (
                recovered_exit.timed_out
                or recovered_exit.returncode != 0
                or not recovered_exit.group_exited_without_cleanup
            ):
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
            raise ValueError("Installed bundle changed during recovery verification")
        report["installed_copy_unchanged"] = True
        report["status"] = "passed"
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        record_failure(report, error)
    except BaseException as error:
        record_failure(report, error)
        report["workspace_retained"] = True
        raise
    finally:
        try:
            for request in requests:
                check_source(request)
            report["original_projects_unchanged"] = True
        except (OSError, ValueError) as error:
            record_failure(report, error)
        try:
            report["original_bundle_unchanged"] = bundle_inventory(bundle) == inventory
            if not report["original_bundle_unchanged"]:
                raise ValueError("Original bundle changed during verification")
        except (OSError, ValueError) as error:
            report["original_bundle_unchanged"] = False
            record_failure(report, error)
        try:
            finish_workspace(workspace, report)
        except (OSError, ValueError) as error:
            record_failure(report, error)
        write_json(output / "verification.json", report)
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
