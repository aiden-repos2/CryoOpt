"""Copy a bundle into a temporary installation and run it outside the checkout."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from tools.desktop.build_inventory import bundle_inventory, write_json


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
        "QML2_IMPORT_PATH",
        "DYLD_LIBRARY_PATH",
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


def smoke(bundle: Path, output: Path, workspace: Path, platform: str | None) -> int:
    executable = bundle_executable(bundle)
    environment = isolated_environment(workspace, platform)
    with output.with_suffix(".log").open("x", encoding="utf-8") as log:
        return subprocess.run(
            [str(executable), "--bundle-smoke", "--output", str(output)],
            cwd=workspace,
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=180,
            check=False,
        ).returncode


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
        if arguments.upgrade_from is not None:
            previous = arguments.upgrade_from.resolve()
            bundle_executable(previous)
            previous_inventory = bundle_inventory(previous)
            shutil.copytree(previous, installed, symlinks=True)
            if smoke(
                installed, output / "before-upgrade", workspace, arguments.qt_platform
            ):
                raise RuntimeError(
                    "previous bundle smoke failed; preserved its evidence"
                )
            installed.rename(workspace / (bundle.name + ".rollback"))
            report["upgrade"] = (
                "different bundle replacement"
                if previous_inventory != inventory
                else "same-build reinstall; not a version upgrade"
            )
        shutil.copytree(bundle, installed, symlinks=True)
        if bundle_inventory(installed) != inventory:
            raise ValueError("installed copy differs from the supplied bundle")
        report["installed_copy_matches"] = True
        status = smoke(installed, output / "smoke", workspace, arguments.qt_platform)
        report["exit_code"] = status
        if status == 0:
            details = json.loads((output / "smoke/smoke.json").read_text())
            if not details.get("frozen") or details.get("status") != "passed":
                raise ValueError("smoke did not report a successful frozen execution")
            report["status"] = "passed"
        installed.rename(workspace / (bundle.name + ".removed"))
        report["removed_from_install_path"] = not installed.exists()
    report["temporary_install_cleaned"] = not workspace.exists()
    write_json(output / "verification.json", report)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
