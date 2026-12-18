"""Build a fresh, native one-folder desktop bundle without installing it."""

import argparse
import importlib.metadata as metadata
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import cast

from tools.desktop.build_inventory import (
    bundle_inventory,
    dependency_notices,
    environment_inventory,
    snapshot_source,
    source_revision,
    write_json,
)
from tools.desktop.bundle_version import source_bundle_versions, version_standard_bundle
from tools.desktop.frozen_python_notice_audit import audit_frozen_python_notices
from tools.desktop.matched_build import prepare_matched_build, select_build_runtime
from tools.desktop.matched_packaging import (
    build_environment,
    finalize_matched_bundle,
    matched_command,
)
from tools.desktop.native_notices import collect_native_notices
from tools.desktop.pyinstaller_policy import PYINSTALLER_EXCLUDES
from tools.desktop.pyside_source_notices import (
    collect_pyside_source_notices,
    verify_bundled_pyside_notices,
)
from tools.desktop.qt_module_notices import collect_qt_module_notices
from tools.desktop.qtbase_bundle_notices import (
    add_qtbase_notices,
    prepare_qtbase_notices,
    verify_qtbase_notices,
)
from tools.desktop.runtime_notices import collect_runtime_notices
from tools.desktop.webengine_source_notices import (
    collect_webengine_source_notices,
    verify_bundled_webengine_notices,
)
from tools.desktop.windows_portable import EXAMPLES, prepare_windows_portable


def prepare_notices(
    snapshot: Path,
    output: Path,
    pyside_source_archive: Path | None = None,
    webengine_source_archive: Path | None = None,
    webengine_source_credits: Path | None = None,
) -> tuple[str, ...]:
    if webengine_source_credits is not None and webengine_source_archive is None:
        raise ValueError("WebEngine source credits require the pinned source archive")
    source_version, _ = source_bundle_versions(snapshot)
    installed_version = metadata.version("cryoopt")
    if source_version != installed_version:
        raise ValueError(
            "Archived CryoOpt source version differs from the installed "
            f"distribution: source={source_version}, installed={installed_version}"
        )
    packages = dependency_notices(
        output / "notices",
        snapshot / "tools/desktop/notices",
        cryoopt_license=snapshot / "LICENSE",
    )
    shutil.copyfile(
        snapshot / "tools/desktop/notices/INDEX.md", output / "notices/INDEX.md"
    )
    providers = collect_runtime_notices(output / "notices/runtime")
    write_json(output / "runtime-inputs.json", providers)
    if pyside_source_archive is not None:
        collect_pyside_source_notices(
            pyside_source_archive,
            snapshot / "tools/desktop/notices",
            output / "notices",
        )
    if webengine_source_archive is not None:
        collect_webengine_source_notices(
            webengine_source_archive,
            output / "notices",
            source_credits=webengine_source_credits,
        )
    return packages


def native_icon(output: Path) -> Path | None:
    extension = {"darwin": "icns", "win32": "ico"}.get(sys.platform)
    return output / f"CryoOpt.{extension}" if extension else None


def prepare_icon(snapshot: Path, output: Path) -> None:
    """Give the native icon a stable filename across build directories."""
    target = native_icon(output)
    if target is not None:
        from PIL import Image

        with Image.open(snapshot / "src/cryoopt/resources/cryoopt.png") as icon:
            icon.save(target)


def build_command(
    snapshot: Path, output: Path, packages: tuple[str, ...], *, windowed: bool = False
) -> list[str]:
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onedir",
        "--name",
        "CryoOpt",
        "--distpath",
        str(output / "dist"),
        "--workpath",
        str(output / "work"),
        "--specpath",
        str(output / "spec"),
        "--paths",
        str(snapshot / "src"),
        "--paths",
        str(snapshot),
        "--additional-hooks-dir",
        str(snapshot / "tools/desktop/hooks"),
        "--collect-submodules",
        "cryoopt",
        "--collect-data",
        "cryoopt",
        "--collect-data",
        "plotly",
        "--collect-data",
        "reportlab",
    ]
    for module in PYINSTALLER_EXCLUDES:
        command.extend(("--exclude-module", module))
    command.extend(
        (
            "--add-data",
            str(output / "notices") + os.pathsep + "cryoopt-notices",
        )
    )
    for package in packages:
        command.extend(("--copy-metadata", package))
    if icon := native_icon(output):
        command.extend(("--icon", str(icon)))
    if sys.platform == "darwin":
        command.extend(("--windowed", "--osx-bundle-identifier", "org.cryoopt.desktop"))
    elif windowed:
        command.append("--windowed")
    command.append(str(snapshot / "tools/desktop/launcher.py"))
    return command


def finalize_bundle(
    bundle: Path,
    output: Path,
    windows_notices: Path | None = None,
) -> None:
    if origin := next(bundle.rglob("*.dist-info/direct_url.json"), None):
        raise ValueError(
            f"Build location in {origin.relative_to(bundle)}. "
            "Install the wheel by name with --no-index --find-links before freezing."
        )
    if sys.platform == "linux":
        target = bundle / "_internal/cryoopt-notices/native-linux"
        if not target.resolve().is_relative_to(bundle.resolve()):
            raise ValueError("Native notice destination escapes the bundle")
        notices = output / "notices/native-linux"
        collect_native_notices(bundle, output / "work/CryoOpt/Analysis-00.toc", notices)
        shutil.copytree(notices, target)
    if windows_notices is not None:
        prepare_windows_portable(bundle, output / "source", windows_notices)
    write_json(output / "bundle-files.json", bundle_inventory(bundle))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, default=Path(__file__).resolve().parents[2]
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--qt-runtime-manifest", type=Path)
    parser.add_argument("--qtbase-source", type=Path)
    parser.add_argument("--qt-module-archives", type=Path)
    parser.add_argument("--pyside-source-archive", type=Path)
    parser.add_argument("--webengine-source-archive", type=Path)
    parser.add_argument("--webengine-source-credits", type=Path)
    parser.add_argument(
        "--exploratory", action="store_true", help="Allow dirty WIP inputs"
    )
    parser.add_argument(
        "--source-revision", help="Caller-supplied archived source revision"
    )
    parser.add_argument(
        "--windowed", action="store_true", help="Hide the Windows diagnostic console"
    )
    parser.add_argument(
        "--windows-notices",
        type=Path,
        help="Stage a portable Windows folder with reviewed native notices",
    )
    arguments = parser.parse_args()
    if arguments.windows_notices is not None and sys.platform != "win32":
        parser.error("--windows-notices requires Windows")
    if arguments.windowed and sys.platform != "win32":
        parser.error("--windowed is for the Windows launcher")
    if arguments.qtbase_source is not None and arguments.qt_runtime_manifest is None:
        parser.error("--qtbase-source requires --qt-runtime-manifest")
    if (
        arguments.webengine_source_credits is not None
        and arguments.webengine_source_archive is None
    ):
        parser.error("--webengine-source-credits requires --webengine-source-archive")
    if sys.platform not in {"darwin", "linux", "win32"}:
        parser.error("native desktop builds require macOS, Linux or Windows")
    if sys.version_info[:2] not in {(3, 12), (3, 13)}:
        parser.error("build with Python 3.12 or 3.13")
    source, output = arguments.source.resolve(), arguments.output.resolve()
    revision = source_revision(source)
    if revision["dirty"] and not arguments.exploratory:
        parser.error("dirty source requires --exploratory; it is not release evidence")
    if revision["revision"] is None and not arguments.source_revision:
        parser.error("archived source requires an explicit --source-revision")
    output.mkdir(parents=True, exist_ok=False)
    snapshot = output / "source"
    extra = tuple(EXAMPLES) if arguments.windows_notices is not None else ()
    source_sizes = snapshot_source(source, snapshot, extra)
    write_json(output / "source-files.json", source_sizes)
    matched = None
    qtbase = None
    if arguments.qt_runtime_manifest is not None:
        matched = prepare_matched_build(arguments.qt_runtime_manifest, output)
        write_json(output / "qt-build-origins.json", select_build_runtime(matched))
        qtbase = prepare_qtbase_notices(arguments.qtbase_source, output, matched)
    environment = environment_inventory()
    write_json(output / "build-environment.json", environment)
    versions = cast(dict[str, str], environment["packages"])
    with (output / "build-environment.lock").open("x", encoding="utf-8") as lock:
        lock.write(
            "# Install CryoOpt from the source directory next to this lock file.\n"
        )
        lock.writelines(
            f"{name}=={version}\n"
            for name, version in versions.items()
            if name != "cryoopt"
        )
    packages = prepare_notices(
        snapshot,
        output,
        arguments.pyside_source_archive,
        arguments.webengine_source_archive,
        arguments.webengine_source_credits,
    )
    if arguments.qt_module_archives is not None:
        collect_qt_module_notices(arguments.qt_module_archives, output / "notices")
    prepare_icon(snapshot, output)
    command = (
        matched_command(snapshot, output, packages, matched)
        if matched is not None
        else build_command(snapshot, output, packages, windowed=arguments.windowed)
    )
    write_json(
        output / "build-inputs.json",
        {
            "vcs": revision,
            "supplied_revision": arguments.source_revision,
            "exploratory": arguments.exploratory,
            "command": command,
            "qt_runtime_manifest": str(matched.manifest_path) if matched else None,
            "pyside_source_archive": (
                str(arguments.pyside_source_archive.resolve())
                if arguments.pyside_source_archive is not None
                else None
            ),
            "webengine_source_archive": (
                str(arguments.webengine_source_archive.resolve())
                if arguments.webengine_source_archive is not None
                else None
            ),
            "webengine_source_credits": (
                str(arguments.webengine_source_credits.resolve())
                if arguments.webengine_source_credits is not None
                else None
            ),
            "working_directory": str(
                matched.manifest.python_root if matched else snapshot
            ),
            "target": f"{sys.platform}-{platform.machine()}",
            "signing": "PyInstaller ad-hoc only; not notarized"
            if sys.platform == "darwin"
            else "not signed",
            "license_review": (
                "Collected notices only; missing texts are listed, not approved"
            ),
        },
    )
    child_environment = build_environment(snapshot, output, matched)
    child_environment["PYTHONIOENCODING"] = "utf-8"
    with (output / "build.log").open("x", encoding="utf-8") as log:
        process = subprocess.Popen(
            command,
            cwd=matched.manifest.python_root if matched else snapshot,
            env=child_environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
        )
        assert process.stdout is not None
        for line in process.stdout:
            print(line, end="", flush=True)
            log.write(line)
            log.flush()
        status = process.wait()
    if status:
        return status
    bundle = (
        output / "dist" / ("CryoOpt.app" if sys.platform == "darwin" else "CryoOpt")
    )
    analysis = (
        output
        / "work"
        / ("matched_runtime" if matched is not None else "CryoOpt")
        / "Analysis-00.toc"
    )
    write_json(
        output / "python-notice-audit.json",
        audit_frozen_python_notices(bundle, output / "notices", analysis_toc=analysis),
    )
    if sys.platform == "darwin" or matched is not None:
        from tools.desktop.matched_notices import add_native_notices

        add_native_notices(bundle, output, analysis)
    if matched is not None:
        add_qtbase_notices(bundle, qtbase)
        finalize_matched_bundle(bundle, matched)
        verify_qtbase_notices(bundle, qtbase)
    elif sys.platform == "darwin":
        version_standard_bundle(snapshot, bundle)
    verify_bundled_pyside_notices(bundle, output / "notices")
    verify_bundled_webengine_notices(bundle, output / "notices")
    finalize_bundle(bundle, output, arguments.windows_notices)
    print(f"Built {bundle}; isolated smoke verification is still required.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
