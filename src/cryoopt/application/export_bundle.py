"""Stage all exported files before moving them into place."""

import os
import shutil
import tempfile
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from cryoopt.application.export_manifest import (
    ExportManifest,
    ExportManifestError,
    export_manifest_json,
)


class ExportErrorKind(StrEnum):
    INVALID_ARTIFACT = "invalid_artifact"
    INVALID_RESULT = INVALID_ARTIFACT
    DESTINATION = "destination"
    WRITE = "write"
    RENDER = "render"


class ResultExportError(ValueError):
    def __init__(self, kind: ExportErrorKind, code: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.code = code


@dataclass(frozen=True, slots=True)
class BundleFile:
    name: str
    data: bytes
    media_type: str


def validated_bundle_files(files: list[BundleFile]) -> tuple[BundleFile, ...]:
    ordered = tuple(sorted(files, key=lambda item: item.name))
    names = tuple(item.name for item in ordered)
    unsafe = any(
        not name or name in {".", "..", "manifest.json"} or "/" in name or "\\" in name
        for name in names
    )
    if unsafe or len(names) != len(set(names)):
        raise ResultExportError(
            ExportErrorKind.WRITE,
            "EXPORT_OUTPUT_INVALID",
            "export output filenames must be unique safe basenames",
        )
    return ordered


def check_export_destination(source: Path | None, destination: Path) -> None:
    if destination.is_symlink() or (
        source is not None and destination.resolve() == source.resolve()
    ):
        _destination_error("export destination cannot be the source file")
    _ensure_destination_empty(destination)


def publish_export_bundle(
    destination: Path,
    files: tuple[BundleFile, ...],
    manifest: ExportManifest,
) -> None:
    try:
        manifest_data = export_manifest_json(manifest)
    except ExportManifestError as exc:
        raise ResultExportError(
            ExportErrorKind.WRITE, "EXPORT_OUTPUT_INVALID", str(exc)
        ) from exc
    publish_export_bundle_bytes(destination, files, manifest_data)


def publish_export_bundle_bytes(
    destination: Path,
    files: tuple[BundleFile, ...],
    manifest_data: bytes,
) -> None:
    """Publish a separately validated manifest with the same atomic file path."""
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(
            tempfile.mkdtemp(prefix=f".{destination.name}.", dir=destination.parent)
        )
    except OSError as exc:
        _write_error("export staging directory could not be created", exc)
    try:
        for item in files:
            (temporary / item.name).write_bytes(item.data)
        (temporary / "manifest.json").write_bytes(manifest_data)
        _publish_directory(temporary, destination)
    except ResultExportError:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    except OSError as exc:
        shutil.rmtree(temporary, ignore_errors=True)
        _write_error("export bundle could not be written", exc)


def _ensure_destination_empty(destination: Path) -> None:
    if not destination.exists():
        return
    if not destination.is_dir():
        _destination_error("export destination must be a directory")
    try:
        if any(destination.iterdir()):
            _destination_error("export destination must be empty")
    except OSError as exc:
        _destination_error("export destination cannot be inspected", exc)


def _publish_directory(temporary: Path, destination: Path) -> None:
    removed_empty = False
    if destination.exists():
        _ensure_destination_empty(destination)
        try:
            destination.rmdir()
            removed_empty = True
        except OSError as exc:
            _destination_error("empty export destination could not be replaced", exc)
    try:
        os.replace(temporary, destination)
    except OSError:
        if removed_empty and not destination.exists():
            destination.mkdir()
        raise


def _destination_error(message: str, cause: OSError | None = None) -> None:
    raise ResultExportError(
        ExportErrorKind.DESTINATION, "EXPORT_DESTINATION_INVALID", message
    ) from cause


def _write_error(message: str, cause: OSError) -> None:
    raise ResultExportError(
        ExportErrorKind.WRITE, "EXPORT_WRITE_FAILED", message
    ) from cause


__all__ = [
    "BundleFile",
    "ExportErrorKind",
    "ResultExportError",
    "check_export_destination",
    "publish_export_bundle",
    "publish_export_bundle_bytes",
    "validated_bundle_files",
]
