"""Collect Ubuntu notices for shipped binaries mapped by PyInstaller analysis."""

import ast
import hashlib
import json
from dataclasses import asdict
from pathlib import Path, PurePosixPath

from tools.desktop.debian_notices import (
    DebianPackage,
    copy_package_notices,
    package_owner,
)


def _hash(path: Path) -> str:
    with path.open("rb") as stream:
        return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def _binary_entries(analysis_toc: Path) -> tuple[list[tuple[str, Path]], str]:
    with analysis_toc.open("rb") as stream:
        payload = stream.read(16 * 1024 * 1024 + 1)
    if len(payload) > 16 * 1024 * 1024:
        raise ValueError("PyInstaller analysis record exceeds the supported size")
    record = ast.literal_eval(payload.decode("utf-8"))
    # PyInstaller 6.22 records the BINARY/EXTENSION table at tuple index 15.
    if (
        not isinstance(record, tuple)
        or len(record) != 20
        or not isinstance(record[15], list)
    ):
        raise ValueError("Unsupported PyInstaller Analysis record")
    entries: dict[str, Path] = {}
    for item in record[15]:
        if (
            not isinstance(item, tuple)
            or len(item) != 3
            or not all(isinstance(v, str) for v in item)
        ):
            raise ValueError("Invalid PyInstaller binary entry")
        relative, source, kind = item
        if kind == "EXTENSION":
            continue
        if kind != "BINARY":
            raise ValueError("Unsupported PyInstaller binary entry type")
        path = PurePosixPath(relative)
        if (
            not relative
            or path.is_absolute()
            or ".." in path.parts
            or "\\" in relative
            or path == PurePosixPath(".")
            or relative != path.as_posix()
            or any(character in relative for character in "\n\r\0")
        ):
            raise ValueError("Bundled binary path must remain relative")
        origin = Path(source)
        if not origin.is_absolute():
            raise ValueError("Binary source path must be absolute")
        if relative in entries and entries[relative] != origin:
            raise ValueError("Conflicting PyInstaller binary destinations")
        entries[relative] = origin
    return sorted(entries.items()), "sha256:" + hashlib.sha256(payload).hexdigest()


def collect_native_notices(
    bundle: Path, analysis_toc: Path, destination: Path
) -> dict[str, object]:
    bundle = bundle.resolve()
    if not bundle.is_dir() or not (bundle / "_internal").is_dir():
        raise ValueError("Expected a Linux one-folder bundle")
    entries, analysis_hash = _binary_entries(analysis_toc)
    targets = [
        (relative, source, bundle / "_internal" / relative)
        for relative, source in entries
    ]
    for _, _, target in targets:
        if not target.resolve().is_relative_to(bundle):
            raise ValueError("Bundled binary link escapes the bundle")
    destination.mkdir(parents=True, exist_ok=False)
    binaries: list[dict[str, object]] = []
    packages: dict[str, dict[str, object]] = {}
    identities: dict[str, DebianPackage] = {}
    for relative, source, target in targets:
        entry: dict[str, object] = {
            "bundle_path": "_internal/" + relative,
            "source_path": str(source),
            "resolved_source_path": str(source.resolve()),
        }
        binaries.append(entry)
        if not target.is_file():
            entry["status"] = "missing_bundle"
            continue
        entry["bundle_sha256"] = _hash(target)
        if not source.is_file():
            entry["status"] = "missing_source"
            continue
        entry["source_sha256"] = _hash(source)
        ownership = package_owner(source)
        entry["ownership"] = {
            **asdict(ownership),
            "candidates": list(ownership.candidates),
        }
        entry["status"] = ownership.status
        package = ownership.package
        if package is not None:
            if package.name in identities and identities[package.name] != package:
                raise ValueError("Package identity changed during notice collection")
            identities[package.name] = package
            if package.name not in packages:
                package_directory = Path("packages") / package.name
                packages[package.name] = {
                    **copy_package_notices(package, destination / package_directory),
                    "directory": package_directory.as_posix(),
                }
            entry["package"] = package.name
    for entry, (_, source, target) in zip(binaries, targets, strict=True):
        for key, path in (("source_sha256", source), ("bundle_sha256", target)):
            if key in entry and entry[key] != _hash(path):
                raise RuntimeError("Binary changed during native-notice collection")
    if _hash(analysis_toc) != analysis_hash:
        raise RuntimeError("PyInstaller analysis changed during notice collection")
    inventory: dict[str, object] = {
        "schema_version": 1,
        "status": "partial",
        "scope": "Local dpkg-owned BINARY entries; not complete bundle attribution",
        "analysis_toc_sha256": analysis_hash,
        "binaries": binaries,
        "packages": packages,
        "limitations": [
            "PyInstaller bootloader and EXTENSION entries are outside this collector",
            "Package texts can describe more source files than the shipped library",
            "Unmatched Qt, wheel and embedded third-party notices remain separate",
            "Copied texts do not establish redistribution or source compliance",
        ],
    }
    with (destination / "inventory.json").open("x", encoding="utf-8") as stream:
        json.dump(inventory, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return inventory
