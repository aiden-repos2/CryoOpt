"""Bounded compatibility record for an explicitly selected Cocoa plugin."""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import cast

QT_VERSION = "6.11.2"
QTBASE_REVISION = "ef55f427f2c8b410d34f8a7681020a3000cf6866"
QT_LIBRARIES = ("QtCore", "QtGui", "QtWidgets")
_MANIFEST_LIMIT = 16 * 1024
_BINARY_LIMIT = 256 * 1024 * 1024
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


class CocoaOverrideError(ValueError):
    """An explicit native plugin selection cannot be safely honored."""


@dataclass(frozen=True)
class CocoaManifest:
    patch_id: str
    source_revision: str
    patch_sha256: str
    plugin_path: Path
    plugin_sha256: str
    qt_libraries: tuple[tuple[str, str], ...]

    @property
    def plugin_root(self) -> Path:
        return self.plugin_path.parent.parent


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise CocoaOverrideError(f"Duplicate manifest key: {key}")
        result[key] = value
    return result


def _object(value: object, keys: set[str], label: str) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) != keys:
        raise CocoaOverrideError(f"{label} must contain exactly {sorted(keys)}")
    return cast(dict[str, object], value)


def _string(value: object, pattern: re.Pattern[str], label: str) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise CocoaOverrideError(f"Invalid {label}")
    return value


def file_sha256(path: Path) -> str:
    """Hash a bounded provider binary without loading it into the process."""
    try:
        if not path.is_file() or path.stat().st_size > _BINARY_LIMIT:
            raise CocoaOverrideError(f"Missing or oversized provider file: {path}")
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > _BINARY_LIMIT:
                    raise CocoaOverrideError(f"Oversized provider file: {path}")
                digest.update(chunk)
        return f"sha256:{digest.hexdigest()}"
    except OSError as error:
        raise CocoaOverrideError(f"Cannot read provider file: {path}") from error


def _plugin_path(directory: Path, value: object) -> Path:
    if not isinstance(value, str) or len(value) > 1024:
        raise CocoaOverrideError("Invalid plugin path")
    relative = PurePosixPath(value)
    if (
        relative.is_absolute()
        or str(relative) != value
        or ".." in relative.parts
        or "\\" in value
        or any(ord(character) < 32 or ord(character) == 127 for character in value)
        or relative.parts[-2:] != ("platforms", "libqcocoa.dylib")
    ):
        raise CocoaOverrideError(
            "Plugin path must be confined to platforms/libqcocoa.dylib"
        )
    plugin = (directory / relative).resolve(strict=True)
    root = plugin.parent.parent
    if (
        not root.is_relative_to(directory)
        or plugin.name != "libqcocoa.dylib"
        or plugin.parent.name != "platforms"
        or {entry.name for entry in root.iterdir()} != {"platforms"}
        or {entry.name for entry in plugin.parent.iterdir()} != {"libqcocoa.dylib"}
    ):
        raise CocoaOverrideError(
            "Plugin root must contain only the confined Cocoa plugin"
        )
    return plugin


def _decode(data: bytes) -> dict[str, object]:
    try:
        value: object = json.loads(
            data.decode("utf-8"), object_pairs_hook=_unique_object
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise CocoaOverrideError("Manifest is not bounded UTF-8 JSON") from error
    return _object(
        value,
        {
            "schema_version",
            "patch_id",
            "source_revision",
            "patch_sha256",
            "platform",
            "architecture",
            "pyside_version",
            "qt_version",
            "plugin",
            "qt_libraries",
        },
        "Manifest",
    )


def load_cocoa_manifest(path: Path) -> CocoaManifest:
    try:
        path = path.resolve(strict=True)
        with path.open("rb") as stream:
            data = stream.read(_MANIFEST_LIMIT + 1)
        if len(data) > _MANIFEST_LIMIT:
            raise CocoaOverrideError("Cocoa manifest exceeds 16 KiB")
        record = _decode(data)
        return _validated_manifest(record, path.parent)
    except (OSError, RuntimeError) as error:
        raise CocoaOverrideError(
            f"Cannot read confined Cocoa manifest/plugin: {path}"
        ) from error


def _validated_manifest(record: dict[str, object], directory: Path) -> CocoaManifest:
    if type(record["schema_version"]) is not int or record["schema_version"] != 1:
        raise CocoaOverrideError("Unsupported Cocoa manifest schema_version")
    for key, expected in (
        ("platform", "darwin"),
        ("architecture", "arm64"),
        ("pyside_version", QT_VERSION),
        ("qt_version", QT_VERSION),
        ("source_revision", QTBASE_REVISION),
    ):
        if record[key] != expected:
            raise CocoaOverrideError(f"Cocoa manifest requires {key}={expected}")
    patch_id = _string(
        record["patch_id"], re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}"), "patch_id"
    )
    patch_hash = _string(record["patch_sha256"], _DIGEST, "patch_sha256")
    plugin = _object(record["plugin"], {"path", "sha256"}, "plugin")
    plugin_hash = _string(plugin["sha256"], _DIGEST, "plugin.sha256")
    libraries = _object(record["qt_libraries"], set(QT_LIBRARIES), "qt_libraries")
    hashes = tuple(
        (name, _string(libraries[name], _DIGEST, name)) for name in QT_LIBRARIES
    )
    plugin_path = _plugin_path(directory, plugin["path"])
    if file_sha256(plugin_path) != plugin_hash:
        raise CocoaOverrideError("Cocoa plugin SHA-256 mismatch")
    return CocoaManifest(
        patch_id, QTBASE_REVISION, patch_hash, plugin_path, plugin_hash, hashes
    )


def verify_provider_hashes(manifest: CocoaManifest, library_directory: Path) -> None:
    for name, expected in manifest.qt_libraries:
        path = library_directory / f"{name}.framework" / "Versions" / "A" / name
        if file_sha256(path) != expected:
            raise CocoaOverrideError(f"Active {name} provider SHA-256 mismatch")
