"""Copy installed interpreter and launcher notices without expanding dependencies."""

import hashlib
import importlib.metadata as metadata
import json
import platform
import sys
import sysconfig
from pathlib import Path, PurePosixPath
from typing import cast

type PlannedNotice = tuple[str, bytes]


def _relative(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    if (
        not value
        or path.is_absolute()
        or ".." in path.parts
        or path == PurePosixPath(".")
        or path.as_posix() != value
        or any(character in value for character in "\\\n\r\0")
    ):
        raise ValueError("Runtime notice metadata paths must remain relative")
    return path


def _contained(path: Path, root: Path) -> Path:
    if not path.is_absolute() or not root.is_absolute():
        raise ValueError("Runtime notice source paths must be absolute")
    resolved = path.resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError("Runtime notice source escapes its provider root")
    return resolved


def _prepare(
    record: dict[str, object],
    relative: str,
    source: Path,
    root: Path,
    planned: list[PlannedNotice],
) -> None:
    resolved = _contained(source, root)
    record["source_path"] = str(source)
    try:
        with source.open("rb") as stream:
            payload = stream.read(2 * 1024 * 1024 + 1)
    except FileNotFoundError:
        record["status"] = "notice_missing"
        return
    if len(payload) > 2 * 1024 * 1024:
        raise ValueError("Runtime notice exceeds the supported text size")
    if not payload.strip():
        record["status"] = "notice_empty"
        return
    record.update(
        status="collected",
        files={
            relative: {
                "source_path": str(source),
                "resolved_source_path": str(resolved),
                "sha256": "sha256:" + hashlib.sha256(payload).hexdigest(),
                "bytes": len(payload),
            }
        },
    )
    planned.append((relative, payload))


def _python_notice(planned: list[PlannedNotice]) -> dict[str, object]:
    root = Path(sys.base_prefix)
    record: dict[str, object] = {
        "version": platform.python_version(),
        "version_detail": sys.version,
        "implementation": sys.implementation.name,
        "source_root": str(root.resolve()),
        "status": "unsupported_interpreter",
        "files": {},
    }
    if sys.implementation.name != "cpython":
        return record
    stdlib = sysconfig.get_path("stdlib")
    if not stdlib:
        record["status"] = "metadata_missing"
        return record
    record["stdlib_path"] = stdlib
    _prepare(record, "cpython/LICENSE.txt", Path(stdlib) / "LICENSE.txt", root, planned)
    if record["status"] == "notice_missing" and sys.platform == "win32":
        _prepare(record, "cpython/LICENSE.txt", root / "LICENSE.txt", root, planned)
    return record


def _pyinstaller_notice(planned: list[PlannedNotice]) -> dict[str, object]:
    distributions = list(metadata.distributions(name="pyinstaller"))
    record: dict[str, object] = {
        "version": None,
        "source_root": None,
        "status": "metadata_missing",
        "files": {},
    }
    if len(distributions) != 1:
        if distributions:
            record.update(
                status="metadata_ambiguous",
                candidate_versions=[
                    distribution.metadata.get("Version")
                    for distribution in distributions
                ],
            )
        return record
    distribution = distributions[0]
    version = distribution.metadata.get("Version")
    record["version"] = version
    if not version or distribution.metadata.get("Name", "").lower() != "pyinstaller":
        return record
    declarations = distribution.metadata.get_all("License-File") or []
    record["declared_license_files"] = declarations
    declared = [_relative(value) for value in declarations]
    copying = [path for path in declared if path.name == "COPYING.txt"]
    if len(copying) != 1:
        if copying:
            record["status"] = "metadata_ambiguous"
        return record
    files = distribution.files
    if files is None:
        return record
    paths = [
        _relative(str(path))
        for path in files
        if path.name in {"METADATA", "COPYING.txt"}
    ]
    roots = [path.parent for path in paths if path.name == "METADATA"]
    if len(roots) != 1:
        if roots:
            record["status"] = "metadata_ambiguous"
        return record
    base = Path(str(distribution.locate_file("")))
    root = Path(str(distribution.locate_file(roots[0])))
    _contained(root, base)
    record["source_root"] = str(root.resolve())
    candidates = sorted(
        set(paths)
        & {
            roots[0] / copying[0],
            roots[0] / "licenses" / copying[0],
        }
    )
    record["candidate_paths"] = [str(path) for path in candidates]
    if len(candidates) != 1:
        record["status"] = "notice_ambiguous" if candidates else "notice_missing"
        return record
    source = Path(str(distribution.locate_file(candidates[0])))
    _prepare(record, "pyinstaller/COPYING.txt", source, root, planned)
    return record


def _public_provider(record: dict[str, object]) -> dict[str, object]:
    files = cast(dict[str, dict[str, object]], record["files"])
    return {
        "version": record["version"],
        "status": record["status"],
        "files": {
            name: {"sha256": info["sha256"], "bytes": info["bytes"]}
            for name, info in files.items()
        },
    }


def collect_runtime_notices(destination: Path) -> dict[str, object]:
    """Ship provider versions and hashes and return file origins to the builder."""
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(
            f"Runtime notice destination already exists: {destination}"
        )
    planned: list[PlannedNotice] = []
    providers = {
        "cpython": _python_notice(planned),
        "pyinstaller": _pyinstaller_notice(planned),
    }
    inventory: dict[str, object] = {
        "schema_version": 1,
        "status": "partial",
        "scope": "Installed CPython and PyInstaller provider texts only",
        "providers": providers,
        "limitations": [
            "Embedded third-party notices and corresponding-source coverage "
            "are separate",
            "Provider text collection does not establish complete bundle attribution",
        ],
    }
    destination.mkdir(parents=True, exist_ok=False)
    for relative, payload in planned:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(payload)
    public = dict(inventory)
    public["providers"] = {k: _public_provider(v) for k, v in providers.items()}
    with (destination / "inventory.json").open("x", encoding="utf-8") as stream:
        json.dump(public, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return inventory
