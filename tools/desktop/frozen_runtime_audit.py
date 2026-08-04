"""Associate PyInstaller's exact final Qt destinations with audited inputs."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING

from packaging.utils import canonicalize_name

from cryoopt.gui.cocoa_manifest import QT_VERSION
from cryoopt.gui.qt_runtime_records import (
    INVENTORY_ENTRIES,
    INVENTORY_LIMIT,
    QtRuntimeError,
    object_fields,
    read_json,
    relative_name,
    runtime_file_sha256,
)
from tools.desktop.frozen_runtime_links import check_collected_links, runtime_path

if TYPE_CHECKING:
    from tools.desktop.matched_build import MatchedBuildInput

_HEADER = {
    "schema_version",
    "manifest_path",
    "manifest_sha256",
    "runtime_inventory_sha256",
    "entries",
}
_DISTRIBUTIONS = {"pyside6", "pyside6-addons", "pyside6-essentials", "shiboken6"}


def audit_path(context: MatchedBuildInput, *, final: bool = False) -> Path:
    name = "qt-bundle-collection.json" if final else "qt-collection.json"
    return context.manifest.root.parent / name


def checked_inputs(
    context: MatchedBuildInput,
) -> tuple[dict[str, dict[str, object]], tuple[str, ...]]:
    from tools.desktop.matched_build import verify_build_input

    if (
        context.manifest.layout != "source"
        or context.manifest_path.resolve(strict=True) != context.manifest_path
        or runtime_file_sha256(context.original_manifest_path)
        != context.original_manifest_sha256
    ):
        raise QtRuntimeError("Matched build inputs changed before finalization")
    files = verify_build_input(context)
    directories = {
        Path(name).parts[1]
        for name in files
        if len(Path(name).parts) > 2 and Path(name).parts[1].endswith(".dist-info")
    }
    suffix = f"-{QT_VERSION}.dist-info"
    if (
        len(directories) != 4
        or {
            canonicalize_name(name.removesuffix(suffix))
            for name in directories
            if name.endswith(suffix)
        }
        != _DISTRIBUTIONS
    ):
        raise QtRuntimeError("Matched runtime requires its four exact metadata trees")
    return files, tuple(sorted(directories))


def _entries(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list) or len(value) > INVENTORY_ENTRIES:
        raise QtRuntimeError("Invalid or oversized Qt collection entries")
    result: list[dict[str, object]] = []
    destinations: set[str] = set()
    for value_item in value:
        if not isinstance(value_item, dict):
            raise QtRuntimeError("Qt collection entry must be an object")
        keys = (
            {"destination", "typecode", "target"}
            if (value_item.get("typecode") == "SYMLINK")
            else {"destination", "source", "typecode", "sha256"}
        )
        item = object_fields(value_item, keys, "Qt collection entry")
        name = relative_name(item["destination"])
        if name in destinations:
            raise QtRuntimeError(f"Duplicate Qt collection destination: {name}")
        destinations.add(name)
        result.append(item)
    return result


def _record(context: MatchedBuildInput, *, final: bool) -> dict[str, object]:
    path = audit_path(context, final=final)
    if path.resolve(strict=True) != path or not path.is_file():
        raise QtRuntimeError("Qt collection audit must be a canonical regular file")
    keys = _HEADER | ({"analysis_audit_sha256"} if final else set())
    record = object_fields(read_json(path, INVENTORY_LIMIT), keys, "Qt collection")
    if (
        type(record["schema_version"]) is not int
        or record["schema_version"] != 1
        or record["manifest_path"] != str(context.manifest_path)
        or record["manifest_sha256"] != runtime_file_sha256(context.manifest_path)
        or record["runtime_inventory_sha256"] != context.manifest.inventory.sha256
        or (
            final
            and record["analysis_audit_sha256"]
            != runtime_file_sha256(audit_path(context))
        )
    ):
        raise QtRuntimeError("Qt collection audit does not match its build inputs")
    return record


def _sources(
    context: MatchedBuildInput,
) -> tuple[dict[tuple[str, str], str], tuple[str, ...]]:
    files, metadata = checked_inputs(context)
    sources: dict[tuple[str, str], str] = {}
    for item in _entries(_record(context, final=False)["entries"]):
        kind = item["typecode"]
        if kind == "SYMLINK":
            relative_name(item["target"], link=True)
            continue
        if kind not in {
            "BINARY",
            "EXTENSION",
            "DATA",
            "PYMODULE",
            "PYMODULE-1",
            "PYMODULE-2",
        }:
            raise QtRuntimeError("Unsupported Qt input typecode")
        source = item["source"]
        if not isinstance(source, str):
            raise QtRuntimeError("Qt collection source must be an absolute path")
        path = Path(source)
        if (
            not path.is_absolute()
            or path.resolve(strict=True) != path
            or not path.is_relative_to(context.manifest.python_root)
        ):
            raise QtRuntimeError("Qt collection source leaves its selected runtime")
        indexed = files.get(path.relative_to(context.manifest.root).as_posix())
        if (
            indexed is None
            or set(indexed) != {"sha256", "bytes"}
            or indexed["sha256"] != item["sha256"]
            or runtime_file_sha256(path) != item["sha256"]
            or path.stat().st_size != indexed["bytes"]
        ):
            raise QtRuntimeError("Qt collection input differs from its inventory")
        if not str(kind).startswith("PYMODULE"):
            sources[(source, kind)] = item["sha256"]
    return sources, metadata


def audit_bundle_collection(
    context: MatchedBuildInput, final_toc: Iterable[tuple[str, str, str]]
) -> dict[str, object]:
    sources, metadata = _sources(context)
    return _audit_bundle(context, final_toc, sources, metadata)


def _audit_bundle(
    context: MatchedBuildInput,
    final_toc: Iterable[tuple[str, str, str]],
    sources: dict[tuple[str, str], str],
    metadata: tuple[str, ...],
) -> dict[str, object]:
    entries: list[dict[str, object]] = []
    found: set[tuple[str, str]] = set()
    destinations: set[str] = set()
    for destination, source, kind in final_toc:
        full = relative_name(destination)
        relative = full.removeprefix("Contents/")
        selected = runtime_path(relative, metadata)
        key = (source, kind)
        if not selected:
            if key in sources:
                raise QtRuntimeError("Selected Qt input has a non-runtime destination")
            continue
        if full == relative or relative in destinations:
            raise QtRuntimeError("Invalid or duplicate final Qt destination")
        destinations.add(relative)
        entry: dict[str, object] = {"destination": relative, "typecode": kind}
        if kind == "SYMLINK":
            entry["target"] = relative_name(source, link=True)
        elif key in sources:
            entry.update(source=source, sha256=sources[key])
            found.add(key)
        else:
            raise QtRuntimeError(f"Final Qt file has no audited input: {destination}")
        entries.append(entry)
        if len(entries) > INVENTORY_ENTRIES:
            raise QtRuntimeError("Final Qt collection exceeds its entry limit")
    if found != set(sources):
        raise QtRuntimeError("Final Qt collection omitted audited input files")
    check_collected_links(entries, metadata, context.manifest.python_root)
    return {
        "schema_version": 1,
        "manifest_path": str(context.manifest_path),
        "manifest_sha256": runtime_file_sha256(context.manifest_path),
        "runtime_inventory_sha256": context.manifest.inventory.sha256,
        "analysis_audit_sha256": runtime_file_sha256(audit_path(context)),
        "entries": sorted(entries, key=lambda item: str(item["destination"])),
    }


def read_bundle_audit(
    context: MatchedBuildInput,
) -> tuple[list[dict[str, object]], tuple[str, ...]]:
    sources, metadata = _sources(context)
    record = _record(context, final=True)
    entries = _entries(record["entries"])
    reconstructed = [
        (
            f"Contents/{item['destination']}",
            str(item.get("target", item.get("source"))),
            str(item["typecode"]),
        )
        for item in entries
    ]
    if _audit_bundle(context, reconstructed, sources, metadata) != record:
        raise QtRuntimeError("Final Qt audit differs from its analyzed inputs")
    return entries, metadata
