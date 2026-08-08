"""Bounded exact-file snapshots for build-owned QtBase source notices."""

import hashlib
import os
import stat
from pathlib import Path
from typing import cast

from cryoopt.gui.qt_runtime_records import digest_string, relative_name
from tools.desktop.qtbase_notices_inputs import FILE_LIMIT, TEXT_LIMIT, TOTAL_LIMIT

FileSet = tuple[tuple[str, str, int], ...]
INVENTORY_LIMIT = TOTAL_LIMIT
ASSOCIATION_LIMIT = 128 * 1024


def digest(payload: bytes) -> str:
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def canonical(path: Path, *, directory: bool = False) -> None:
    if path.resolve(strict=True) != path:
        raise ValueError("QtBase bundle notices must use canonical paths without links")
    mode = path.lstat().st_mode
    if not (stat.S_ISDIR(mode) if directory else stat.S_ISREG(mode)):
        raise ValueError("QtBase bundle notices require regular files and directories")


def read_payload(path: Path, limit: int) -> bytes:
    canonical(path)
    with path.open("rb") as stream:
        payload = stream.read(limit + 1)
    if len(payload) > limit:
        raise ValueError("QtBase bundle notice exceeds its byte limit")
    return payload


def inventory_files(inventory: dict[str, object]) -> FileSet:
    files = inventory.get("files")
    if not isinstance(files, dict) or not files or len(files) > FILE_LIMIT:
        raise ValueError("Invalid QtBase bundle notice file set")
    result: list[tuple[str, str, int]] = []
    total = 0
    for name, value in files.items():
        relative = relative_name(name)
        if not relative.startswith("source/") or not isinstance(value, dict):
            raise ValueError("Invalid QtBase bundle notice payload record")
        record = cast(dict[str, object], value)
        size = record.get("bytes")
        if type(size) is not int or not 0 <= size <= TEXT_LIMIT:
            raise ValueError("Invalid QtBase bundle notice byte count")
        total += size
        if total > TOTAL_LIMIT:
            raise ValueError("QtBase bundle notice set exceeds its byte limit")
        result.append((relative, digest_string(record.get("sha256")), size))
    return tuple(sorted(result))


def snapshot(root: Path, files: FileSet) -> dict[str, bytes]:
    canonical(root, directory=True)
    expected = {name for name, _, _ in files}
    directories = {
        parent.as_posix()
        for name in expected
        for parent in Path(name).parents
        if parent != Path(".")
    }
    found: set[str] = set()
    visited = 0

    def failed(error: OSError) -> None:
        raise error

    for directory, children, names in os.walk(root, onerror=failed):
        visited += len(children) + len(names)
        if visited > FILE_LIMIT * 20:
            raise ValueError("QtBase bundle notice scan exceeds its entry limit")
        for name in children:
            path = Path(directory) / name
            canonical(path, directory=True)
            if path.relative_to(root).as_posix() not in directories:
                raise ValueError("Unexpected QtBase bundle notice directory")
        for name in names:
            path = Path(directory) / name
            canonical(path)
            found.add(path.relative_to(root).as_posix())
    if found != expected:
        raise ValueError("QtBase bundle notice files differ from their inventory")
    payloads: dict[str, bytes] = {}
    for name, expected_hash, size in files:
        limit = INVENTORY_LIMIT if name == "inventory.json" else TEXT_LIMIT
        if name == "association.json":
            limit = ASSOCIATION_LIMIT
        payload = read_payload(root / name, limit)
        if len(payload) != size or digest(payload) != expected_hash:
            raise ValueError("QtBase bundle notice hash or size changed")
        payloads[name] = payload
    return payloads
