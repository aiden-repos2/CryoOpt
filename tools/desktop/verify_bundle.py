"""Copy a bundle into a temporary installation and run it outside the checkout."""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from cryoopt.contracts.run import AnalysisRun
from tools.desktop.build_inventory import bundle_inventory, file_hash, write_json
from tools.desktop.bundle_version import verified_bundle_version
from tools.desktop.process_groups import run_owned_process
from tools.desktop.replacement_verification import read_smoke as _read_smoke
from tools.desktop.replacement_verification import reopened_report
from tools.desktop.replacement_verification import (
    replacement_label as _replacement_label,
)
from tools.desktop.replacement_verification import verify_reopened as _verify_reopened
from tools.desktop.verification_workspace import (
    create_workspace,
    finish_workspace,
    record_failure,
)

__all__ = ["_read_smoke", "_replacement_label", "_verify_reopened", "main", "smoke"]


def bundle_executable(bundle: Path) -> Path:
    path = (
        bundle / "Contents/MacOS/CryoOpt"
        if bundle.suffix == ".app"
        else bundle / ("CryoOpt.exe" if sys.platform == "win32" else "CryoOpt")
    )
    if not path.is_file() or not os.access(path, os.X_OK):
        raise ValueError("bundle must contain its executable CryoOpt launcher")
    return path


def isolated_environment(directory: Path, qt_platform: str | None) -> dict[str, str]:
    environment = os.environ.copy()
    for name in (
        "PYTHONHOME",
        "PYTHONPATH",
        "VIRTUAL_ENV",
        "QT_PLUGIN_PATH",
        "QT_QPA_PLATFORM_PLUGIN_PATH",
        "QML2_IMPORT_PATH",
        "DYLD_LIBRARY_PATH",
        "DYLD_FRAMEWORK_PATH",
        "LD_LIBRARY_PATH",
        "QTWEBENGINE_DISABLE_SANDBOX",
        "QTWEBENGINE_CHROMIUM_FLAGS",
    ):
        environment.pop(name, None)
    environment["PATH"] = os.defpath
    environment["PYTHONNOUSERSITE"] = "1"
    for name, child in (
        ("XDG_CACHE_HOME", "cache"),
        ("XDG_CONFIG_HOME", "config"),
        ("XDG_DATA_HOME", "data"),
        ("MPLCONFIGDIR", "matplotlib"),
    ):
        environment[name] = str(directory / child)
    if qt_platform:
        environment["QT_QPA_PLATFORM"] = qt_platform
    else:
        environment.pop("QT_QPA_PLATFORM", None)
    return environment


def smoke(
    bundle: Path,
    output: Path,
    workspace: Path,
    platform: str | None,
    *,
    project: Path | None = None,
) -> int:
    executable = bundle_executable(bundle)
    environment = isolated_environment(workspace, platform)
    command = [str(executable), "--bundle-smoke", "--output", str(output)]
    if project is not None:
        command.extend(("--project", str(project)))
    outcome = run_owned_process(
        command, workspace, environment, output.with_suffix(".log"), timeout=180
    )
    if outcome.timed_out or not outcome.group_exited_without_cleanup:
        return 1
    return outcome.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--upgrade-from", type=Path)
    parser.add_argument(
        "--qt-platform", help="Use offscreen only for a labeled widget test"
    )
    arguments = parser.parse_args()
    if os.name not in {"posix", "nt"}:
        parser.error("isolated bundle verification requires macOS, Linux or Windows")
    bundle, output = arguments.bundle.resolve(), arguments.output.resolve()
    bundle_executable(bundle)
    inventory = bundle_inventory(bundle)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "tested-bundle.json", inventory)
    report: dict[str, object] = {"status": "failed", "upgrade": "not tested"}
    workspace = create_workspace(output, "cryoopt-desktop-install-", report)
    installed = workspace / bundle.name
    project: Path | None = None
    previous_run: AnalysisRun | None = None
    previous_hash = ""
    originals = [("original_bundle_unchanged", bundle, inventory)]
    saved_files: list[tuple[str, Path, str]] = []
    same_bundle = False
    try:
        package_version = verified_bundle_version(bundle)
        if arguments.upgrade_from is not None:
            previous = arguments.upgrade_from.resolve()
            bundle_executable(previous)
            previous_inventory = bundle_inventory(previous)
            originals.append(
                ("previous_bundle_unchanged", previous, previous_inventory)
            )
            write_json(output / "previous-tested-bundle.json", previous_inventory)
            report["previous_bundle_path"] = str(previous)
            same_bundle = previous_inventory == inventory
            shutil.copytree(previous, installed, symlinks=True)
            previous_matches = bundle_inventory(installed) == previous_inventory
            report["previous_installed_copy_matches"] = previous_matches
            if not previous_matches:
                raise ValueError("installed copy differs from the previous bundle")
            if smoke(
                installed, output / "before-upgrade", workspace, arguments.qt_platform
            ):
                raise RuntimeError(
                    "previous bundle smoke failed; preserved its evidence"
                )
            _, previous_run = _read_smoke(output / "before-upgrade")
            project = output / "before-upgrade/saved-project.json"
            previous_hash = file_hash(project)
            report.update(
                previous_project_path=str(project), previous_project_hash=previous_hash
            )
            saved_files.append(("previous_project_unchanged", project, previous_hash))
            previous_result = output / "before-upgrade/analysis-run.json"
            result_hash = file_hash(previous_result)
            report["previous_run_file_hash"] = result_hash
            saved_files.append(("previous_run_unchanged", previous_result, result_hash))
            installed.rename(workspace / (bundle.name + ".rollback"))
        shutil.copytree(bundle, installed, symlinks=True)
        if bundle_inventory(installed) != inventory:
            raise ValueError("installed copy differs from the supplied bundle")
        report["installed_copy_matches"] = True
        status = smoke(
            installed,
            output / "smoke",
            workspace,
            arguments.qt_platform,
            project=project,
        )
        report["exit_code"] = status
        if status == 0:
            details, current_run = _read_smoke(output / "smoke")
            if package_version is not None:
                packages = details.get("packages")
                if (
                    not isinstance(packages, dict)
                    or packages.get("cryoopt") != package_version
                ):
                    raise ValueError("macOS bundle version differs from its runtime")
                report["bundle_package_version"] = package_version
            if project is not None and previous_run is not None:
                _verify_reopened(
                    project, previous_hash, previous_run, details, current_run
                )
                report.update(reopened_report(same_bundle, previous_run, current_run))
            report["status"] = "passed"
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        record_failure(report, error)
    except BaseException as error:
        record_failure(report, error)
        report["workspace_retained"] = True
        raise
    finally:
        for key, original, expected in originals:
            try:
                report[key] = bundle_inventory(original) == expected
                if not report[key]:
                    raise ValueError(f"Original bundle changed: {original}")
            except (OSError, ValueError) as error:
                report[key] = False
                record_failure(report, error)
        for key, path, expected_hash in saved_files:
            try:
                report[key] = path.is_file() and file_hash(path) == expected_hash
                if not report[key]:
                    raise ValueError(f"Previously saved file changed: {path}")
            except OSError as error:
                report[key] = False
                record_failure(report, error)
            except ValueError as error:
                record_failure(report, error)
        try:
            finish_workspace(workspace, report, installed=installed)
        except (OSError, ValueError) as error:
            record_failure(report, error)
        write_json(output / "verification.json", report)
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
