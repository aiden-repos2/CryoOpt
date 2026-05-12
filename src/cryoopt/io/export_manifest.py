"""Check export filenames, sizes and checksums against the manifest."""

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path

from cryoopt.contracts.export import ExportFileEntry, ExportManifest
from cryoopt.json_types import JsonValue

MAX_EXPORT_MANIFEST_BYTES = 1024 * 1024


class ExportManifestError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def export_manifest_json(manifest: ExportManifest, *, indent: int | None = 2) -> bytes:
    payload = manifest.model_dump(mode="json", exclude_none=True)
    data = (
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=indent,
            sort_keys=True,
            separators=(",", ":") if indent is None else None,
        )
        + "\n"
    ).encode()
    if len(data) > MAX_EXPORT_MANIFEST_BYTES:
        raise ExportManifestError(
            "EXPORT_MANIFEST_TOO_LARGE", "export manifest exceeds the size limit"
        )
    return data


def read_export_manifest_bytes(path: str | Path) -> bytes:
    try:
        with Path(path).open("rb") as stream:
            data = stream.read(MAX_EXPORT_MANIFEST_BYTES + 1)
    except OSError as exc:
        raise ExportManifestError(
            "EXPORT_MANIFEST_UNREADABLE", "export manifest could not be read"
        ) from exc
    if len(data) > MAX_EXPORT_MANIFEST_BYTES:
        raise ExportManifestError(
            "EXPORT_MANIFEST_TOO_LARGE", "export manifest exceeds the size limit"
        )
    return data


def load_export_manifest(data: bytes) -> ExportManifest:
    if len(data) > MAX_EXPORT_MANIFEST_BYTES:
        raise ExportManifestError(
            "EXPORT_MANIFEST_TOO_LARGE", "export manifest exceeds the size limit"
        )
    _strict_document(data)
    try:
        return ExportManifest.model_validate_json(data, strict=True)
    except (RecursionError, ValueError) as exc:
        raise ExportManifestError(
            "EXPORT_MANIFEST_SCHEMA_INVALID",
            "export manifest does not match schema version 1",
        ) from exc


def verify_export_bundle(directory: str | Path) -> ExportManifest:
    root = Path(directory)
    if root.is_symlink() or not root.is_dir():
        raise ExportManifestError(
            "EXPORT_BUNDLE_INVALID", "export bundle must be a regular directory"
        )
    manifest = load_export_manifest(read_export_manifest_bytes(root / "manifest.json"))
    expected = {"manifest.json", *(item.filename for item in manifest.files)}
    actual = {item.name for item in root.iterdir()}
    if actual != expected:
        raise ExportManifestError(
            "EXPORT_BUNDLE_CONTENT_MISMATCH",
            "export bundle files do not match the manifest",
        )
    for entry in manifest.files:
        _verify_file(root / entry.filename, entry)
    return manifest


def _verify_file(path: Path, entry: ExportFileEntry) -> None:
    if path.is_symlink() or not path.is_file():
        raise ExportManifestError(
            "EXPORT_BUNDLE_FILE_INVALID", f"{entry.filename} is not a regular file"
        )
    try:
        size = path.stat().st_size
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as exc:
        raise ExportManifestError(
            "EXPORT_BUNDLE_FILE_UNREADABLE", f"{entry.filename} could not be read"
        ) from exc
    actual_hash = f"sha256:{digest.hexdigest()}"
    if size != entry.byte_size or actual_hash != entry.sha256:
        raise ExportManifestError(
            "EXPORT_BUNDLE_FILE_MISMATCH",
            f"{entry.filename} does not match its size and hash",
        )


def _strict_document(data: bytes) -> None:
    try:
        value = json.loads(
            data.decode("utf-8"),
            parse_constant=_reject_nonfinite,
            object_pairs_hook=_unique_object,
        )
    except (
        UnicodeDecodeError,
        json.JSONDecodeError,
        RecursionError,
        ValueError,
    ) as exc:
        raise ExportManifestError(
            "EXPORT_MANIFEST_JSON_INVALID",
            "export manifest is not strict UTF-8 JSON",
        ) from exc
    if not isinstance(value, dict):
        raise ExportManifestError(
            "EXPORT_MANIFEST_JSON_INVALID", "export manifest root must be an object"
        )


def _reject_nonfinite(token: str) -> None:
    del token
    raise ValueError("non-finite JSON numbers are prohibited")


def _unique_object(pairs: Iterable[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
    result: dict[str, JsonValue] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key {key!r}")
        result[key] = value
    return result


__all__ = [
    "MAX_EXPORT_MANIFEST_BYTES",
    "ExportManifestError",
    "export_manifest_json",
    "load_export_manifest",
    "read_export_manifest_bytes",
    "verify_export_bundle",
]
