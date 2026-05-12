"""Immutable analysis-run envelope and pinned provenance snapshots."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import Field, model_validator

from cryoopt.contracts.balances import StageBalance, SystemBalance
from cryoopt.contracts.base import CheckedRecord, FrozenContract
from cryoopt.contracts.cable_results import CableAssemblyResult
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
from cryoopt.contracts.project import Scenario, SystemProject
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
    calculation_scenario_snapshot: Scenario
    project_fingerprint: Sha256Digest
    project_fingerprint_policy: str = Field(min_length=1, max_length=100)
    input_fingerprint: Sha256Digest
    fingerprint_policy: str = Field(min_length=1, max_length=100)
    normalized_project_snapshot: FrozenMapping[str, JsonValue]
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
    record_snapshot: FrozenMapping[str, JsonValue] | None = None

    @model_validator(mode="after")
    def validate_record_snapshot_identity(self) -> "CatalogSnapshotEntry":
        snapshot = self.record_snapshot
        if snapshot is not None and (
            snapshot.get("source_kind") != "inline"
            or snapshot.get("record_id") != self.record_id
            or snapshot.get("record_version") != self.record_version
        ):
            raise ValueError("catalog record snapshot must match its pinned identity")
        return self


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
    python_version: str = Field(min_length=1, max_length=100)
    platform: str = Field(min_length=1, max_length=300)
    dependencies: tuple[str, ...] = ()
    locale: str | None = None


class AnalysisRun(CheckedRecord):
    """Results for one scenario and the inputs used to calculate them."""

    run_schema_version: Literal[1] = 1
    run_id: Identifier
    created_at_utc: datetime
    engine: EngineIdentity
    input: RunInput
    catalog_snapshot: tuple[CatalogSnapshotEntry, ...] = ()
    evidence_snapshot: tuple[ModelEvidenceSnapshot, ...] = Field(min_length=1)
    numerical_policy: RunNumericalPolicy
    contributions: tuple[Contribution, ...]
    cable_results: tuple[CableAssemblyResult, ...] = ()
    stage_balances: tuple[StageBalance, ...] = Field(min_length=1)
    system_balance: SystemBalance
    diagnostics: tuple[Diagnostic, ...] = ()
    status: RunStatus
    result_fingerprint: Sha256Digest
    result_fingerprint_policy: str = Field(min_length=1, max_length=100)
    environment: RunEnvironment
    artifact_hash_policy: str = Field(
        title="Checksum policy", min_length=1, max_length=100
    )

    @model_validator(mode="after")
    def validate_run(self) -> "AnalysisRun":
        if self.created_at_utc.utcoffset() != UTC.utcoffset(self.created_at_utc):
            raise ValueError("analysis-run timestamp must use UTC")
        from cryoopt.contracts.run_validation import validate_analysis_run

        validate_analysis_run(self)
        return self
