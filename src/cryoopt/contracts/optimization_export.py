"""Versioned manifest for a derived optimization export bundle."""

from typing import Literal

from pydantic import Field, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.export import ExportFileEntry
from cryoopt.contracts.identifiers import Identifier, Sha256Digest

type FigureFormat = Literal["png", "svg"]
_REQUIRED_FILES = frozenset(
    {
        "optimization_candidates.csv",
        "optimization_case_runs.csv",
        "optimization_report.json",
    }
)
_MAX_FILE_BYTES = 100 * 1024 * 1024
_MAX_TOTAL_BYTES = 250 * 1024 * 1024


class OptimizationExportManifest(FrozenContract):
    export_schema_version: Literal[1]
    artifact_type: Literal["optimization_study"] = Field(title="Source type")
    problem_id: Identifier
    problem_fingerprint: Sha256Digest
    result_id: Identifier
    result_artifact_hash: Sha256Digest = Field(title="Result checksum")
    result_fingerprint: Sha256Digest
    completion_status: Literal["complete", "complete_unverified", "cancelled"]
    report_semantic_hash: Sha256Digest
    requested_figure_formats: tuple[FigureFormat, ...]
    files: tuple[ExportFileEntry, ...]

    @model_validator(mode="after")
    def validate_manifest(self) -> "OptimizationExportManifest":
        if self.requested_figure_formats != tuple(
            sorted(set(self.requested_figure_formats))
        ):
            raise ValueError("figure formats must be unique and ordered")
        names = tuple(item.filename for item in self.files)
        if names != tuple(sorted(set(names))):
            raise ValueError("export entries must be unique and ordered")
        required = _REQUIRED_FILES | {
            f"optimization_pareto.{item}" for item in self.requested_figure_formats
        }
        allowed = required | {"optimization_report.pdf"}
        if not required <= set(names) or not set(names) <= allowed:
            raise ValueError("optimization export filenames do not match request")
        if (
            any(item.byte_size > _MAX_FILE_BYTES for item in self.files)
            or sum(item.byte_size for item in self.files) > _MAX_TOTAL_BYTES
        ):
            raise ValueError("optimization export exceeds its file limits")
        return self


__all__ = ["OptimizationExportManifest"]
