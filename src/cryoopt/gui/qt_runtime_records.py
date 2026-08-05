"""Qt-free records and bounded readers for an explicitly selected runtime."""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import cast

from cryoopt.gui.cocoa_manifest import CocoaOverrideError

BINARY_LIMIT = 2 * 1024**3
INVENTORY_LIMIT = 8 * 1024**2
INVENTORY_ENTRIES = 20_000
FROZEN_MANIFEST_RELATIVE = "Resources/qt-runtime.json"
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


class QtRuntimeError(CocoaOverrideError):
    """An explicit complete Qt runtime cannot be safely selected."""


@dataclass(frozen=True)
class RuntimeFile:
    path: Path
    sha256: str


@dataclass(frozen=True)
class RuntimeManifest:
    root: Path
    layout: str
    python_root: Path
    inventory: RuntimeFile
    patches: tuple[tuple[str, str], ...]
    frameworks: tuple[tuple[str, RuntimeFile], ...]
    bindings: tuple[tuple[str, RuntimeFile], ...]
    plugins: tuple[tuple[str, RuntimeFile], ...]

    @property
    def libraries(self) -> Path:
        return self.python_root / "PySide6/Qt/lib"


def object_fields(value: object, keys: set[str], label: str) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) != keys:
        raise QtRuntimeError(f"{label} must contain exactly {sorted(keys)}")
    return cast(dict[str, object], value)


def digest_string(value: object) -> str:
    if not isinstance(value, str) or _DIGEST.fullmatch(value) is None:
        raise QtRuntimeError("Invalid runtime SHA-256")
    return value


def relative_name(value: object, *, link: bool = False) -> str:
    if not isinstance(value, str) or not value or len(value) > 1024:
        raise QtRuntimeError("Invalid runtime relative path")
    path = PurePosixPath(value)
    if (
        path.is_absolute()
        or path.as_posix() != value
        or value == "."
        or (not link and ".." in path.parts)
        or "\\" in value
        or any(
            ord(char) < 32 or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF
            for char in value
        )
    ):
        raise QtRuntimeError("Runtime paths must be canonical relative names")
    return value


def regular_file(root: Path, relative: str) -> Path:
    path = root / relative
    resolved = path.resolve(strict=True)
    if resolved != path or not resolved.is_relative_to(root) or not path.is_file():
        raise QtRuntimeError(
            f"Runtime provider must be a canonical confined file: {relative}"
        )
    return resolved


def file_record(root: Path, value: object) -> RuntimeFile:
    record = object_fields(value, {"path", "sha256"}, "Runtime file")
    return RuntimeFile(
        regular_file(root, relative_name(record["path"])),
        digest_string(record["sha256"]),
    )


def runtime_file_sha256(path: Path) -> str:
    """Hash a runtime image in chunks without importing its native provider."""
    try:
        if not path.is_file() or path.stat().st_size > BINARY_LIMIT:
            raise QtRuntimeError(f"Missing or oversized runtime file: {path}")
        digest = hashlib.sha256()
        total = 0
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                total += len(chunk)
                if total > BINARY_LIMIT:
                    raise QtRuntimeError(f"Oversized runtime file: {path}")
                digest.update(chunk)
        return f"sha256:{digest.hexdigest()}"
    except OSError as error:
        raise QtRuntimeError(f"Cannot read runtime file: {path}") from error


def read_bounded(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise QtRuntimeError(f"Runtime JSON exceeds its byte limit: {path.name}")
    return data


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise QtRuntimeError(f"Duplicate runtime JSON key: {key}")
        result[key] = value
    return result


def decode_json(data: bytes) -> object:
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except (UnicodeError, ValueError, RecursionError) as error:
        raise QtRuntimeError("Runtime record is not bounded UTF-8 JSON") from error


def read_json(path: Path, limit: int) -> object:
    return decode_json(read_bounded(path, limit))


def read_inventory(
    inventory: RuntimeFile, manifest: Path, *, root: Path | None = None
) -> dict[str, dict[str, object]]:
    root = manifest.parent if root is None else root
    data = read_bounded(inventory.path, INVENTORY_LIMIT)
    if "sha256:" + hashlib.sha256(data).hexdigest() != inventory.sha256:
        raise QtRuntimeError("Runtime inventory SHA-256 mismatch")
    record = object_fields(decode_json(data), {"files", "bytes"}, "Runtime inventory")
    files = record["files"]
    if not isinstance(files, dict) or len(files) > INVENTORY_ENTRIES:
        raise QtRuntimeError("Runtime inventory exceeds its entry limit or is invalid")
    declared = record["bytes"]
    if type(declared) is not int or declared < 0:
        raise QtRuntimeError("Invalid runtime inventory byte total")
    total = 0
    validated: dict[str, dict[str, object]] = {}
    excluded = {inventory.path, manifest}
    for name, value in files.items():
        relative = relative_name(name)
        path = root / relative
        if path in excluded or path.resolve() in excluded:
            raise QtRuntimeError(
                "Runtime inventory cannot include itself or its manifest"
            )
        if not path.resolve().is_relative_to(root):
            raise QtRuntimeError("Runtime inventory path escapes its root")
        if isinstance(value, dict) and set(value) == {"symlink"}:
            item = object_fields(value, {"symlink"}, "Inventory link")
            target = relative_name(item["symlink"], link=True)
            if (
                not path.is_symlink()
                or str(path.readlink()) != target
                or not path.resolve(strict=True).is_relative_to(root)
            ):
                raise QtRuntimeError(
                    "Inventory link must match a confined runtime link"
                )
        else:
            item = object_fields(value, {"sha256", "bytes"}, "Inventory file")
            digest_string(item["sha256"])
            size = item["bytes"]
            if type(size) is not int or not 0 <= size <= BINARY_LIMIT:
                raise QtRuntimeError("Invalid inventory file byte count")
            total += size
        validated[relative] = item
    if total != declared:
        raise QtRuntimeError("Runtime inventory byte total does not match its files")
    return validated
