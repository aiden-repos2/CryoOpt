"""Immutable analysis-run envelope and pinned provenance snapshots."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import Field, model_validator

from cryoopt.contracts.balances import StageBalance, SystemBalance
from cryoopt.contracts.base import CheckedRecord, FrozenContract
from cryoopt.contracts.catalog import LicensingStatus
from cryoopt.contracts.contributions import Contribution
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.identifiers import (
    Identifier,
    ModelId,
    PolicyId,
    Sha256Digest,
    Version,
)
from cryoopt.contracts.immutable_mapping import FrozenMapping
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.provenance import EvidenceReference, EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
)
from cryoopt.json_types import JsonValue


class EngineIdentity(FrozenContract):
    package_version: Version
    build_id: str | None = Field(default=None, max_length=200)


class RunInput(FrozenContract):
    project_id: Identifier
    scenario_id: Identifier
    source_artifact_hash: Sha256Digest = Field(title="Source checksum")
    source_project_snapshot: SystemProject
    input_fingerprint: Sha256Digest
    fingerprint_policy: str = Field(min_length=1, max_length=100)
    normalized_snapshot: FrozenMapping[str, JsonValue]

    @property
    def source_checksum(self) -> str:
        return self.source_artifact_hash


class CatalogSnapshotEntry(FrozenContract):
    catalog_id: Identifier
    catalog_version: Version
    manifest_hash: Sha256Digest
    record_id: Identifier
    record_version: Version
    record_hash: Sha256Digest
    evidence_status: EvidenceStatus
    licensing_status: LicensingStatus


class ModelEvidenceSnapshot(FrozenContract):
    model_id: ModelId
    model_version: Version
    model_card: EvidenceReference
    validation_evidence: tuple[EvidenceReference, ...] = ()


class RunNumericalPolicy(FrozenContract):
    policy_id: PolicyId
    policy_version: int = Field(ge=1)
    physical_constants_version: Version


class RunStatus(FrozenContract):
    calculation_status: CalculationStatus
    applicability_status: ApplicabilityStatus
    evidence_status: EvidenceStatus
    feasibility_status: FeasibilityStatus


class RunEnvironment(FrozenContract):
    python_version: str
    platform: str
    dependencies: tuple[str, ...] = ()
    locale: str | None = None


class AnalysisRun(CheckedRecord):
    """Structural draft envelope; it does not establish scientific admissibility."""

    run_schema_version: Literal[1] = 1
    run_id: Identifier
    created_at_utc: datetime
    engine: EngineIdentity
    input: RunInput
    catalog_snapshot: tuple[CatalogSnapshotEntry, ...] = ()
    evidence_snapshot: tuple[ModelEvidenceSnapshot, ...] = Field(min_length=1)
    numerical_policy: RunNumericalPolicy
    contributions: tuple[Contribution, ...]
    stage_balances: tuple[StageBalance, ...] = Field(min_length=1)
    system_balance: SystemBalance
    diagnostics: tuple[Diagnostic, ...] = ()
    status: RunStatus
    result_fingerprint: Sha256Digest
    result_fingerprint_policy: str = Field(min_length=1, max_length=100)
    environment: RunEnvironment

    @model_validator(mode="after")
    def require_utc_timestamp(self) -> "AnalysisRun":
        if self.created_at_utc.utcoffset() != UTC.utcoffset(self.created_at_utc):
            raise ValueError("analysis-run timestamp must use UTC")
        return self
