"""Copy a bundle into a temporary installation and run it outside the checkout."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import cast

from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.project_json import read_system_project
from cryoopt.io.run_json import load_analysis_run, read_run_bytes
from tools.desktop.build_inventory import bundle_inventory, file_hash, write_json
from tools.desktop.replacement_results import scientific_results_match


def bundle_executable(bundle: Path) -> Path:
    path = (
        bundle / "Contents/MacOS/CryoOpt"
        if bundle.suffix == ".app"
        else bundle / "CryoOpt"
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
    with output.with_suffix(".log").open("x", encoding="utf-8") as log:
        return subprocess.run(
            command,
            cwd=workspace,
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=180,
            check=False,
        ).returncode


def _read_smoke(output: Path) -> tuple[dict[str, object], AnalysisRun]:
    payload = json.loads((output / "smoke.json").read_text())
    if not isinstance(payload, dict):
        raise ValueError("smoke report must be an object")
    details = cast(dict[str, object], payload)
    if details.get("frozen") is not True or details.get("status") != "passed":
        raise ValueError("smoke did not report a successful frozen execution")
    run = load_analysis_run(read_run_bytes(output / "analysis-run.json"))
    if details.get("result_fingerprint") != run.result_fingerprint:
        raise ValueError("smoke report differs from its saved analysis result")
    packages = details.get("packages")
    if (
        not isinstance(packages, dict)
        or packages.get("cryoopt") != run.engine.package_version
    ):
        raise ValueError("smoke package version differs from its saved analysis result")
    if (
        read_system_project(output / "saved-project.json")
        != run.input.source_project_snapshot
    ):
        raise ValueError("saved project differs from the recorded analysis input")
    return details, run


def _verify_reopened(
    project: Path,
    expected_hash: str,
    previous: AnalysisRun,
    details: dict[str, object],
    current: AnalysisRun,
) -> None:
    if file_hash(project) != expected_hash:
        raise ValueError("previous saved project changed during replacement")
    if (
        details.get("existing_project_supplied") is not True
        or details.get("source_project_unchanged") is not True
        or details.get("input_project_path") != str(project)
        or details.get("opened_project_path") != str(project)
        or details.get("input_project_hash") != expected_hash
        or details.get("opened_project_hash") != expected_hash
    ):
        raise ValueError(
            "new application did not reopen the exact previous saved project"
        )
    if (
        current.input.source_project_snapshot != read_system_project(project)
        or current.input.input_fingerprint != previous.input.input_fingerprint
        or not scientific_results_match(previous, current)
    ):
        raise ValueError(
            "reopened project changed the recorded input or scientific result"
        )


def _replacement_label(same_bundle: bool, previous: str, current: str) -> str:
    if same_bundle:
        return "same-build reinstall; not a version upgrade"
    if previous == current:
        return (
            f"different bundle replacement; same package version {current}; "
            "not a version upgrade"
        )
    return (
        f"different-version bundle replacement ({previous} -> {current}); "
        "no schema migration claimed"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--upgrade-from", type=Path)
    parser.add_argument(
        "--qt-platform", help="Use offscreen only for a labeled widget test"
    )
    arguments = parser.parse_args()
    bundle, output = arguments.bundle.resolve(), arguments.output.resolve()
    bundle_executable(bundle)
    inventory = bundle_inventory(bundle)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "tested-bundle.json", inventory)
    report: dict[str, object] = {"status": "failed", "upgrade": "not tested"}
    status = 1
    with tempfile.TemporaryDirectory(prefix="cryoopt-desktop-install-") as temporary:
        workspace = Path(temporary)
        installed = workspace / bundle.name
        project: Path | None = None
        previous_run: AnalysisRun | None = None
        previous_hash = ""
        same_bundle = False
        try:
            if arguments.upgrade_from is not None:
                previous = arguments.upgrade_from.resolve()
                bundle_executable(previous)
                previous_inventory = bundle_inventory(previous)
                write_json(output / "previous-tested-bundle.json", previous_inventory)
                report["previous_bundle_path"] = str(previous)
                same_bundle = previous_inventory == inventory
                shutil.copytree(previous, installed, symlinks=True)
                previous_matches = bundle_inventory(installed) == previous_inventory
                report["previous_installed_copy_matches"] = previous_matches
                if not previous_matches:
                    raise ValueError("installed copy differs from the previous bundle")
                if smoke(
                    installed,
                    output / "before-upgrade",
                    workspace,
                    arguments.qt_platform,
                ):
                    raise RuntimeError(
                        "previous bundle smoke failed; preserved its evidence"
                    )
                _, previous_run = _read_smoke(output / "before-upgrade")
                project = output / "before-upgrade/saved-project.json"
                previous_hash = file_hash(project)
                report["previous_project_path"] = str(project)
                report["previous_project_hash"] = previous_hash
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
                if project is not None and previous_run is not None:
                    _verify_reopened(
                        project, previous_hash, previous_run, details, current_run
                    )
                    report["previous_project_reopened"] = True
                    report["scientific_result_preserved"] = True
                    report["previous_run_checksum"] = previous_run.checksum
                    report["current_run_checksum"] = current_run.checksum
                    report["previous_result_fingerprint"] = (
                        previous_run.result_fingerprint
                    )
                    report["current_result_fingerprint"] = (
                        current_run.result_fingerprint
                    )
                    report["previous_package_version"] = (
                        previous_run.engine.package_version
                    )
                    report["current_package_version"] = (
                        current_run.engine.package_version
                    )
                    report["scientific_result_diff"] = (
                        "exact result fingerprint"
                        if previous_run.engine.package_version
                        == current_run.engine.package_version
                        else "exact saved-output projections; engine version excluded"
                    )
                    report["upgrade"] = _replacement_label(
                        same_bundle,
                        previous_run.engine.package_version,
                        current_run.engine.package_version,
                    )
                report["status"] = "passed"
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            status = 1
            report["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            if project is not None:
                try:
                    unchanged = (
                        project.is_file() and file_hash(project) == previous_hash
                    )
                except OSError as exc:
                    unchanged = False
                    report["error"] = f"Could not recheck previous project: {exc}"
                report["previous_project_unchanged"] = unchanged
                if not unchanged:
                    status = 1
                    report["status"] = "failed"
                    report.setdefault("error", "Previous saved project changed")
            if installed.exists():
                installed.rename(workspace / (bundle.name + ".removed"))
            report["removed_from_install_path"] = not installed.exists()
    report["temporary_install_cleaned"] = not workspace.exists()
    write_json(output / "verification.json", report)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
