"""Deterministic export-bundle manifest values."""

import json
from dataclasses import dataclass
from enum import StrEnum


class ExportSourceType(StrEnum):
    ANALYSIS_RUN = "analysis_run"
    SCENARIO_COMPARISON = "scenario_comparison"


@dataclass(frozen=True, slots=True)
class ExportFileEntry:
    filename: str
    media_type: str
    byte_size: int
    sha256: str

    def __post_init__(self) -> None:
        if not self.filename or not self.media_type or self.byte_size < 0:
            raise ValueError("export file metadata must be complete")
        if not _is_digest(self.sha256):
            raise ValueError("export file hash must be a SHA-256 digest")


@dataclass(frozen=True, slots=True)
class ExportManifest:
    export_schema_version: int
    artifact_type: ExportSourceType
    project_id: str
    project_fingerprint: str
    artifact_hash: str
    requested_figure_formats: tuple[str, ...]
    files: tuple[ExportFileEntry, ...]
    scenario_id: str | None = None
    scenario_fingerprint: str | None = None
    result_fingerprint: str | None = None
    comparison_fingerprint: str | None = None

    def __post_init__(self) -> None:
        if self.export_schema_version != 1:
            raise ValueError("unsupported export manifest version")
        formats = self.requested_figure_formats
        if formats != tuple(sorted(set(formats))) or not set(formats) <= {
            "png",
            "svg",
        }:
            raise ValueError("figure formats must be canonical PNG/SVG values")
        filenames = tuple(item.filename for item in self.files)
        if filenames != tuple(sorted(set(filenames))) or "manifest.json" in filenames:
            message = "export files must be unique, sorted, and exclude manifest"
            raise ValueError(message)
        if not _is_digest(self.project_fingerprint) or not _is_digest(self.checksum):
            raise ValueError("manifest file identities must be SHA-256 digests")
        run_values = (
            self.scenario_id,
            self.scenario_fingerprint,
            self.result_fingerprint,
        )
        if self.artifact_type is ExportSourceType.ANALYSIS_RUN:
            if any(item is None for item in run_values):
                raise ValueError("run exports require scenario and result identities")
            if self.diff_fingerprint is not None:
                raise ValueError(
                    "run exports cannot contain a scenario diff fingerprint"
                )
        elif any(item is not None for item in run_values):
            raise ValueError("scenario exports cannot contain run identities")
        if (
            self.artifact_type is ExportSourceType.SCENARIO_COMPARISON
            and self.diff_fingerprint is None
        ):
            raise ValueError("scenario exports require a scenario diff fingerprint")
        for value in (
            self.scenario_fingerprint,
            self.result_fingerprint,
            self.diff_fingerprint,
        ):
            if value is not None and not _is_digest(value):
                raise ValueError("manifest scientific identity must be SHA-256")


def export_manifest_json(manifest: ExportManifest, *, indent: int | None = 2) -> bytes:
    payload = {
        "artifact_hash": manifest.checksum,
        "artifact_type": manifest.artifact_type.value,
        "comparison_fingerprint": manifest.diff_fingerprint,
        "export_schema_version": manifest.export_schema_version,
        "files": [
            {
                "byte_size": item.byte_size,
                "filename": item.filename,
                "media_type": item.media_type,
                "sha256": item.sha256,
            }
            for item in manifest.files
        ],
        "project_fingerprint": manifest.project_fingerprint,
        "project_id": manifest.project_id,
        "requested_figure_formats": list(manifest.requested_figure_formats),
        "result_fingerprint": manifest.result_fingerprint,
        "scenario_fingerprint": manifest.scenario_fingerprint,
        "scenario_id": manifest.scenario_id,
    }
    return (
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=indent,
            sort_keys=True,
            separators=(",", ":") if indent is None else None,
        )
        + "\n"
    ).encode()


def _is_digest(value: str) -> bool:
    if not value.startswith("sha256:") or len(value) != 71:
        return False
    return all(character in "0123456789abcdef" for character in value[7:])


__all__ = [
    "ExportFileEntry",
    "ExportManifest",
    "ExportSourceType",
    "export_manifest_json",
]
