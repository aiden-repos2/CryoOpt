"""Versioned export-bundle manifest contracts."""

from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from cryoopt.contracts.base import CheckedRecord, FrozenContract
from cryoopt.contracts.identifiers import Identifier, Sha256Digest
from cryoopt.contracts.run import EngineIdentity, RunEnvironment


class ExportSourceType(StrEnum):
    ANALYSIS_RUN = "analysis_run"
    SCENARIO_COMPARISON = "scenario_comparison"


class ExportFileEntry(FrozenContract):
    filename: str = Field(min_length=1, max_length=255)
    media_type: str = Field(min_length=1, max_length=200)
    byte_size: int = Field(ge=0)
    sha256: Sha256Digest

    @model_validator(mode="after")
    def require_safe_filename(self) -> "ExportFileEntry":
        unsafe = (
            self.filename in {".", "..", "manifest.json"}
            or "/" in self.filename
            or "\\" in self.filename
        )
        if unsafe:
            raise ValueError("export filenames must be safe basenames")
        return self


class ExportManifest(CheckedRecord):
    export_schema_version: Literal[1] = 1
    artifact_type: ExportSourceType = Field(title="Source type")
    project_id: Identifier
    project_fingerprint: Sha256Digest
    exporter: EngineIdentity
    environment: RunEnvironment
    requested_figure_formats: tuple[str, ...]
    files: tuple[ExportFileEntry, ...]
    scenario_id: Identifier | None = None
    scenario_fingerprint: Sha256Digest | None = None
    result_fingerprint: Sha256Digest | None = None
    comparison_fingerprint: Sha256Digest | None = Field(
        default=None, title="Diff fingerprint"
    )

    @model_validator(mode="after")
    def validate_manifest(self) -> "ExportManifest":
        formats = self.requested_figure_formats
        if formats != tuple(sorted(set(formats))) or not set(formats) <= {
            "png",
            "svg",
        }:
            raise ValueError("figure formats must be ordered PNG/SVG values")
        filenames = tuple(item.filename for item in self.files)
        if filenames != tuple(sorted(set(filenames))):
            raise ValueError("export files must be unique and ordered")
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
        else:
            if any(item is not None for item in run_values):
                raise ValueError("scenario exports cannot contain run identities")
            if self.diff_fingerprint is None:
                raise ValueError("scenario exports require a scenario diff fingerprint")
        return self

    @property
    def diff_fingerprint(self) -> str | None:
        return self.comparison_fingerprint


__all__ = ["ExportFileEntry", "ExportManifest", "ExportSourceType"]
