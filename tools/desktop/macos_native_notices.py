"""Attach local Conda notices to the native libraries shipped on macOS."""

import re
import sys
from dataclasses import asdict
from pathlib import Path

from tools.desktop.build_inventory import file_hash, write_json
from tools.desktop.conda_notices import CondaIndex, copy_package_notices
from tools.desktop.native_notices import _binary_entries


def collect_macos_native_notices(
    bundle: Path,
    analysis_toc: Path,
    destination: Path,
    *,
    prefix: Path | None = None,
) -> dict[str, object]:
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"Native notice destination exists: {destination}")
    bundle = bundle.resolve(strict=True)
    frameworks = bundle / "Contents/Frameworks"
    if bundle.suffix != ".app" or not frameworks.is_dir():
        raise ValueError("Expected a macOS application bundle")
    if frameworks.resolve() != frameworks:
        raise ValueError("Native framework directory must be a real directory")
    prefix = (prefix or Path(sys.base_prefix)).resolve(strict=True)
    index = CondaIndex(prefix)
    entries, analysis_hash = _binary_entries(analysis_toc)
    selected = [
        (relative, source)
        for relative, source in entries
        if source.is_relative_to(prefix) or source.resolve().is_relative_to(prefix)
    ]
    targets = []
    for relative, source in selected:
        if len(Path(relative).parts) != 1 and not re.fullmatch(
            r"Python\.framework/Versions/3\.(?:12|13)/Python", relative
        ):
            raise ValueError("Unsupported interpreter-library bundle layout")
        target = frameworks / relative
        if not target.resolve().is_relative_to(frameworks):
            raise ValueError("Bundled native library escapes Frameworks")
        targets.append((relative, source, target))
    destination.mkdir(parents=True, exist_ok=False)
    binaries: list[dict[str, object]] = []
    packages: dict[str, dict[str, object]] = {}
    for relative, source, target in targets:
        entry: dict[str, object] = {
            "bundle_path": "Contents/Frameworks/" + relative,
            "source_path": str(source),
            "resolved_source_path": str(source.resolve()),
        }
        binaries.append(entry)
        if not target.is_file():
            entry["status"] = "missing_bundle"
            continue
        entry["bundle_sha256"] = file_hash(target)
        if not source.is_file():
            entry["status"] = "missing_source"
            continue
        entry["source_sha256"] = file_hash(source)
        ownership = index.owner(source)
        entry["ownership"] = asdict(ownership)
        entry["status"] = ownership.status
        if ownership.package is not None:
            entry["package"] = ownership.package.identity
        notice_packages = (
            (ownership.package,)
            if ownership.package is not None
            else ownership.candidate_packages
        )
        entry["notice_packages"] = [package.identity for package in notice_packages]
        for package in notice_packages:
            if package.identity not in packages:
                directory = Path("packages") / package.identity
                packages[package.identity] = {
                    **copy_package_notices(package, destination / directory),
                    "directory": directory.as_posix(),
                }
    for entry, (_, source, target) in zip(binaries, targets, strict=True):
        for key, path in (("source_sha256", source), ("bundle_sha256", target)):
            if key in entry and file_hash(path) != entry[key]:
                raise RuntimeError("Native library changed during notice collection")
    if file_hash(analysis_toc) != analysis_hash:
        raise RuntimeError("PyInstaller Analysis changed during notice collection")
    inventory: dict[str, object] = {
        "schema_version": 1,
        "status": "partial",
        "scope": "Local Conda ownership of interpreter-prefix BINARY entries",
        "interpreter_prefix": str(prefix),
        "analysis_toc_sha256": analysis_hash,
        "binaries": binaries,
        "packages": packages,
        "excluded_binary_count": len(entries) - len(selected),
        "limitations": [
            "Wheel, Qt, PyInstaller and EXTENSION notices are separate",
            "Unmatched ownership and missing cached texts remain explicit",
            "Overlapping ownership retains every candidate's notices, not a winner",
            "Package attribution is not complete corresponding-source coverage",
        ],
    }
    write_json(destination / "inventory.json", inventory)
    return inventory
