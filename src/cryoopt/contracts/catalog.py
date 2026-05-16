"""Pinned catalog and record-reference contracts."""

from enum import StrEnum
from pathlib import PurePosixPath, PureWindowsPath
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.identifiers import Identifier, Sha256Digest, Version
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.record_provenance import RecordProvenance


class SourceKind(StrEnum):
    BUNDLED = "bundled"
    PROJECT_RELATIVE = "project_relative"
    USER_SNAPSHOT = "user_snapshot"


class LicensingStatus(StrEnum):
    APPROVED = "approved"
    USER_SUPPLIED = "user_supplied"
    METADATA_ONLY = "metadata_only"
    RIGHTS_UNCLEAR = "rights_unclear"


ConditionText = Annotated[str, StringConstraints(min_length=1, max_length=1000)]


class CatalogManifestReference(FrozenContract):
    catalog_id: Identifier
    catalog_version: Version
    content_hash: Sha256Digest
    source_kind: SourceKind
    resource_path: str | None = Field(default=None, min_length=1, max_length=500)
    expected_evidence_status: EvidenceStatus
    expected_licensing_status: LicensingStatus

    @model_validator(mode="after")
    def validate_resource_path(self) -> "CatalogManifestReference":
        needs_path = self.source_kind is not SourceKind.BUNDLED
        if needs_path != (self.resource_path is not None):
            raise ValueError(
                "only project-relative and user snapshots require resource_path"
            )
        if self.resource_path is not None:
            posix_path = PurePosixPath(self.resource_path)
            windows_path = PureWindowsPath(self.resource_path)
            escapes = ".." in posix_path.parts or ".." in windows_path.parts
            if (
                posix_path.is_absolute()
                or windows_path.is_absolute()
                or bool(windows_path.drive)
                or "\\" in self.resource_path
                or escapes
            ):
                raise ValueError("resource_path must stay within the project boundary")
        return self


class RecordReference(FrozenContract):
    source_kind: Literal["catalog"] = "catalog"
    catalog_id: Identifier
    record_id: Identifier
    record_version: Version


class InlineRecordIdentity(FrozenContract):
    source_kind: Literal["inline"] = "inline"
    record_id: Identifier
    record_version: Version
    origin_note: str = Field(min_length=1, max_length=2000)
    source_conditions: tuple[ConditionText, ...] = Field(min_length=1)
    provenance: RecordProvenance | None = None
