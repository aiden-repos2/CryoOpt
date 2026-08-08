"""Retain the distinct upstream and Cocoa configuration records."""

from pathlib import Path

from cryoopt.gui.cocoa_manifest import QT_VERSION, QTBASE_REVISION
from cryoopt.gui.qt_runtime_manifest import PATCH_NAMES
from cryoopt.gui.qt_runtime_records import read_bounded, relative_name
from tools.desktop.qtbase_notices_metadata import module_version
from tools.desktop.qtbase_source_kit_records import SourceKitInputs, regular_input


def source_files(inputs: SourceKitInputs) -> list[Path]:
    source = inputs.source
    if (
        read_bounded(regular_input(source / ".tag"), 256).decode().strip()
        != QTBASE_REVISION
    ):
        raise ValueError("Unexpected QtBase source revision")
    if (
        module_version(read_bounded(regular_input(source / ".cmake.conf"), 64 * 1024))
        != QT_VERSION
    ):
        raise ValueError("Unexpected QtBase source version")
    names = {".tag", ".cmake.conf"}
    for patch in PATCH_NAMES:
        for line in (
            read_bounded(inputs.patch_project / patch, 1024**2)
            .decode("utf-8")
            .splitlines()
        ):
            if line.startswith("+++ "):
                name = line[4:].split("\t", 1)[0]
                if not name.startswith("b/"):
                    raise ValueError("Source-kit patches must name resulting b/ files")
                names.add(relative_name(name[2:]))
    if len(names) == 2:
        raise ValueError("Source-kit patches have no resulting source files")
    return [source / name for name in sorted(names)]


def _cache(build: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    text = read_bounded(regular_input(build / "CMakeCache.txt"), 2 * 1024**2).decode(
        "utf-8"
    )
    for line in text.splitlines():
        if not line or line.startswith(("#", "//")):
            continue
        key, separator, value = line.partition("=")
        name, typed, _kind = key.partition(":")
        if not separator or not typed or name in result:
            raise ValueError("Malformed or duplicate source-kit CMake cache entry")
        result[name] = value
    return result


def build_files(
    inputs: SourceKitInputs, *, cocoa: bool
) -> tuple[list[Path], dict[str, str]]:
    build = inputs.cocoa_build if cocoa else inputs.upstream_build
    settings = _cache(build)
    expected = {
        "CMAKE_HOME_DIRECTORY": str(inputs.patch_project if cocoa else inputs.source),
        "CMAKE_BUILD_TYPE": "Release",
        "CMAKE_GENERATOR": "Ninja",
        "CMAKE_OSX_ARCHITECTURES": "arm64",
        "CMAKE_OSX_DEPLOYMENT_TARGET": "13.0",
    }
    if cocoa:
        expected.update(
            {
                "QTBASE_SOURCE": str(inputs.source),
                "CRYOOPT_COCOA_REPAIR": "tree-parent",
                "CMAKE_PREFIX_PATH": str(inputs.upstream_build),
                **{
                    f"Qt6{name}_DIR": str(
                        inputs.upstream_build / f"lib/cmake/Qt6{name}"
                    )
                    for name in ("Core", "Gui", "Widgets")
                },
            }
        )
    for name, value in expected.items():
        if settings.get(name) != value:
            raise ValueError(f"Source-kit build association differs: {name}")
    names = {
        "CMakeCache.txt",
        "build.ninja",
        "CMakeFiles/CMakeConfigureLog.yaml",
    }
    for name in (
        "config.summary",
        "config.opt",
        "config.redo",
        ".ninja_log",
        ".ninja_deps",
    ):
        path = build / name
        if path.exists() or path.is_symlink():
            names.add(name)
    compiler_files = {
        path.relative_to(build).as_posix()
        for pattern in (
            "CMakeFiles/*/CMake*Compiler.cmake",
            "CMakeFiles/*/CMakeSystem.cmake",
        )
        for path in build.glob(pattern)
    }
    for suffix in ("CMakeCXXCompiler.cmake", "CMakeSystem.cmake"):
        if not any(name.endswith("/" + suffix) for name in compiler_files):
            raise ValueError(
                f"Missing source-kit compiler/configuration record: {suffix}"
            )
    return [build / name for name in sorted(names | compiler_files)], settings
