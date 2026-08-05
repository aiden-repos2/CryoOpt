"""Reject mixed Qt discoveries and preserve required collected runtime inputs."""

import posixpath
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from cryoopt.gui.cocoa_manifest import QT_LIBRARIES
from cryoopt.gui.qt_runtime_records import QtRuntimeError, relative_name
from tools.desktop.build_inventory import file_hash
from tools.desktop.matched_build import MatchedBuildInput, verify_build_input
from tools.desktop.matched_build_checks import runtime_metadata

type TocEntry = tuple[str, str, str]
_DIRECT = {"QtCore", "QtGui", "QtWidgets", "QtWebEngineCore", "QtWebEngineWidgets"}
_FRAMEWORKS = _DIRECT | {"QtDBus", "QtNetwork", "QtQml", "QtQuick"}


def verify_qt_discovery(context: MatchedBuildInput, qt_info: Any) -> dict[str, object]:
    verify_build_input(context)
    package = context.manifest.python_root / "PySide6"
    if (
        qt_info.namespace != "PySide6"
        or tuple(qt_info.version or ()) != (6, 11, 2)
        or Path(qt_info.package_location).resolve(strict=True) != package
        or Path(qt_info.qt_lib_dir).resolve(strict=True) != package / "Qt/lib"
    ):
        raise QtRuntimeError("PyInstaller discovered a different Qt package or version")
    expected = {
        "PrefixPath": package / "Qt",
        "LibrariesPath": package / "Qt/lib",
        "PluginsPath": package / "Qt/plugins",
        "TranslationsPath": package / "Qt/translations",
        "DataPath": package / "Qt",
        "QmlImportsPath": package / "Qt/qml",
    }
    locations: dict[str, str] = {}
    for name, destination in expected.items():
        value = qt_info.location.get(name)
        if not isinstance(value, str) or Path(value).resolve() != destination:
            raise QtRuntimeError(f"PyInstaller Qt discovery disagrees on {name}")
        locations[name] = str(destination)
    return {
        "schema_version": 1,
        "manifest_path": str(context.manifest_path),
        "package_location": str(package),
        "version": list(qt_info.version),
        "locations": locations,
    }


def _qt_name(name: str) -> bool:
    parts = PurePosixPath(name).parts
    return any(
        part in {"PySide6", "shiboken6", "PyQt6", "PyQt5", "PySide2"}
        or part.startswith(("PySide6.", "shiboken6.", "libpyside6", "libshiboken6"))
        or (part.startswith("Qt") and part.endswith(".framework"))
        or (
            part.endswith(".dist-info")
            and part.lower().startswith(("pyside", "shiboken"))
        )
        or part.startswith("libQt")
        or part in {"libqcocoa.dylib", "libqoffscreen.dylib", "QtWebEngineProcess"}
        for part in parts
    )


def _build_notice(
    context: MatchedBuildInput, destination: str, source: Path, typecode: str
) -> bool:
    parts = PurePosixPath(destination).parts
    if parts[0] != "cryoopt-notices":
        return False
    expected = context.manifest.root.parent / "notices" / Path(*parts[1:])
    if (
        typecode != "DATA"
        or source != expected
        or not source.is_file()
        or source.resolve(strict=True) != source
    ):
        raise QtRuntimeError("Notice data must match its canonical build-owned source")
    return True


def _required_sources(
    context: MatchedBuildInput, files: dict[str, dict[str, object]]
) -> set[Path]:
    manifest = context.manifest
    groups = (
        dict(manifest.frameworks),
        dict(manifest.bindings),
        dict(manifest.plugins),
    )
    names = (
        _FRAMEWORKS,
        {f"PySide6.{name}" for name in _DIRECT} | {"shiboken6.Shiboken"},
        {"cocoa", "offscreen"},
    )
    required: set[Path] = set()
    for providers, needed in zip(groups, names, strict=True):
        if not needed.issubset(providers):
            raise QtRuntimeError("Selected runtime is missing a required Qt dependency")
        required.update(providers[name].path for name in needed)
    for name in QT_LIBRARIES:
        for filename in ("Info.plist", "PrivacyInfo.xcprivacy"):
            required.add(
                manifest.libraries / f"{name}.framework/Versions/A/Resources/{filename}"
            )
    metadata_roots = tuple(runtime_metadata(manifest.python_root).values())
    webengine = manifest.libraries / "QtWebEngineCore.framework/Versions/A"
    webengine_files: set[Path] = set()
    for relative, value in files.items():
        if "sha256" not in value:
            continue
        path = manifest.root / relative
        if "_CodeSignature" in path.parts:
            continue
        if any(path.is_relative_to(directory) for directory in metadata_roots):
            required.add(path)
        if path.is_relative_to(webengine / "Resources") or path.is_relative_to(
            webengine / "Helpers"
        ):
            webengine_files.add(path)
    if not {"QtWebEngineProcess", "qtwebengine_resources.pak", "icudtl.dat"}.issubset(
        path.name for path in webengine_files
    ):
        raise QtRuntimeError("Selected runtime is missing WebEngine helper/resources")
    return required | webengine_files


def _validate_links(links: dict[str, str], destinations: set[str]) -> None:
    for destination in links:
        current, visited = destination, set()
        while True:
            parts = PurePosixPath(current).parts
            prefix = next(
                (
                    "/".join(parts[:count])
                    for count in range(1, len(parts) + 1)
                    if "/".join(parts[:count]) in links
                ),
                None,
            )
            if prefix is None:
                break
            if prefix in visited:
                raise QtRuntimeError("Qt collection contains a symbolic-link cycle")
            visited.add(prefix)
            target = relative_name(links[prefix], link=True)
            suffix = current.removeprefix(prefix).lstrip("/")
            current = posixpath.normpath(
                posixpath.join(posixpath.dirname(prefix), target, suffix)
            )
            if current == ".." or current.startswith("../"):
                raise QtRuntimeError("Qt collection link escapes its destination root")
        if current not in destinations and not any(
            name.startswith(current + "/") for name in destinations
        ):
            raise QtRuntimeError("Qt collection contains an unresolved symbolic link")


def verify_qt_collection(
    context: MatchedBuildInput,
    binaries: Iterable[TocEntry],
    datas: Iterable[TocEntry],
    *,
    pure: Iterable[TocEntry] = (),
) -> dict[str, object]:
    files = verify_build_input(context)
    root = context.manifest.python_root
    entries: dict[str, dict[str, object]] = {}
    destinations: dict[str, tuple[str, str]] = {}
    links: dict[str, str] = {}
    sources: set[Path] = set()
    for raw in (*binaries, *datas, *pure):
        if len(raw) != 3 or any(not isinstance(item, str) for item in raw):
            raise QtRuntimeError("Invalid PyInstaller collection entry")
        destination, source_name, typecode = raw
        relative_name(destination)
        identity = (source_name, typecode)
        previous = destinations.setdefault(destination, identity)
        if previous != identity:
            raise QtRuntimeError(f"Conflicting collection destination: {destination}")
        source = Path(source_name)
        if _build_notice(context, destination, source, typecode):
            continue
        selected = source.is_absolute() and source.resolve().is_relative_to(root)
        if not selected and not _qt_name(destination) and not _qt_name(source_name):
            continue
        if typecode == "SYMLINK":
            links[destination] = source_name
            entries[destination] = {
                "destination": destination,
                "typecode": typecode,
                "target": source_name,
            }
            continue
        if typecode not in {"BINARY", "EXTENSION", "DATA"} and not typecode.startswith(
            "PYMODULE"
        ):
            raise QtRuntimeError(f"Unexpected Qt collection type: {typecode}")
        if not selected or not source.is_file():
            raise QtRuntimeError(
                f"Qt collection source is outside its selected tree: {source}"
            )
        source = source.resolve(strict=True)
        relative = source.relative_to(context.manifest.root).as_posix()
        digest = file_hash(source)
        if files.get(relative, {}).get("sha256") != digest:
            raise QtRuntimeError(
                f"Qt collection source differs from its inventory: {source}"
            )
        sources.add(source)
        entries[destination] = {
            "destination": destination,
            "source": str(source),
            "typecode": typecode,
            "sha256": digest,
        }
    _validate_links(links, set(destinations))
    for group, kind in (
        (context.manifest.frameworks, "BINARY"),
        (context.manifest.bindings, "EXTENSION"),
        (context.manifest.plugins, "BINARY"),
    ):
        for _, provider in group:
            if provider.path not in sources:
                continue
            destination = provider.path.relative_to(root).as_posix()
            entry = entries.get(destination, {})
            if (
                entry.get("source") != str(provider.path)
                or entry.get("typecode") != kind
            ):
                raise QtRuntimeError(
                    "Qt provider has the wrong collection destination/type"
                )
    missing = _required_sources(context, files) - sources
    if missing:
        raise QtRuntimeError(
            f"Qt collection omitted required runtime inputs: {sorted(missing)}"
        )
    if verify_build_input(context) != files:
        raise QtRuntimeError("Build runtime changed during collection audit")
    return {
        "schema_version": 1,
        "manifest_path": str(context.manifest_path),
        "manifest_sha256": file_hash(context.manifest_path),
        "runtime_inventory_sha256": context.manifest.inventory.sha256,
        "entries": [entries[name] for name in sorted(entries)],
    }
