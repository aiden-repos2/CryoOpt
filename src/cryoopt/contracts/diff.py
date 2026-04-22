"""Schema for a saved scenario diff."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, model_validator

from cryoopt.contracts.base import CheckedRecord, FrozenContract
from cryoopt.contracts.diagnostics import Diagnostic, DiagnosticCode
from cryoopt.contracts.identifiers import (
    Identifier,
    ModelId,
    PolicyId,
    Sha256Digest,
    Version,
)
from cryoopt.contracts.run import EngineIdentity, RunEnvironment, RunStatus
from cryoopt.contracts.status import ApplicabilityStatus, CalculationStatus
from cryoopt.contracts.validation import ValidationStatus


class DiffStatus(StrEnum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    FAILED = "failed"


class StageMetricId(StrEnum):
    SIGNED_BALANCE = "signed_balance"
    COOLING_REQUIRED = "cooling_required"
    CAPACITY_REQUIRED = "capacity_required"
    CAPACITY = "capacity"
    MARGIN = "margin"
    UTILIZATION = "utilization"
    RESERVE_FRACTION = "reserve_fraction"


class CableMetricId(StrEnum):
    MASS = "mass"
    DELAY = "delay"
    ATTENUATION = "attenuation"
    INPUT_POWER = "input_power"
    OUTPUT_POWER = "output_power"
    LOST_POWER = "lost_power"


class MetricScope(StrEnum):
    STAGE = "stage"
    CABLE = "cable"


class DiffModelVersion(FrozenContract):
    model_id: ModelId
    model_version: Version


class DiffCatalogManifest(FrozenContract):
    catalog_id: Identifier
    catalog_version: Version
    manifest_hash: Sha256Digest


class DiffBasisSnapshot(FrozenContract):
    project_id: Identifier
    source_artifact_hash: Sha256Digest = Field(title="Source checksum")
    project_fingerprint: Sha256Digest
    fingerprint_policy: str = Field(min_length=1, max_length=100)
    engine: EngineIdentity
    model_versions: tuple[DiffModelVersion, ...] = Field(min_length=1)
    catalog_manifests: tuple[DiffCatalogManifest, ...] = ()
    numerical_policy_id: PolicyId
    numerical_policy_version: int = Field(ge=1)
    physical_constants_version: Version

    @model_validator(mode="after")
    def validate_canonical_pins(self) -> "DiffBasisSnapshot":
        model_ids = tuple(item.model_id for item in self.model_versions)
        if model_ids != tuple(sorted(set(model_ids))):
            raise ValueError("scenario basis model versions must be unique and ordered")
        catalog_ids = tuple(item.catalog_id for item in self.catalog_manifests)
        if catalog_ids != tuple(sorted(set(catalog_ids))):
            raise ValueError(
                "scenario basis catalog manifests must be unique and ordered"
            )
        return self

    @property
    def source_checksum(self) -> str:
        return self.source_artifact_hash


class SourceValueStatus(StrEnum):
    AVAILABLE = "available"
    OUTCOME_UNAVAILABLE = "outcome_unavailable"
    STAGE_MISSING = "stage_missing"
    CABLE_MISSING = "cable_missing"
    CABLE_UNAVAILABLE = "cable_unavailable"
    METRIC_UNAVAILABLE = "metric_unavailable"


class DeltaStatus(StrEnum):
    AVAILABLE = "available"
    OUTCOME_INELIGIBLE = "outcome_ineligible"
    BASELINE_INELIGIBLE = "baseline_ineligible"
    SOURCE_UNAVAILABLE = "source_unavailable"
    BASELINE_UNAVAILABLE = "baseline_unavailable"
    RELATIVE_UNDEFINED = "relative_undefined"
    NUMERIC_INVALID = "numeric_invalid"


class CableStatusReference(FrozenContract):
    cable_id: Identifier
    calculation_status: CalculationStatus
    applicability_status: ApplicabilityStatus


class RunOutcomeReference(CheckedRecord):
    outcome_type: Literal["analysis_run"] = "analysis_run"
    scenario_id: Identifier
    basis: DiffBasisSnapshot
    run_id: Identifier
    input_fingerprint: Sha256Digest
    result_fingerprint: Sha256Digest
    status: RunStatus
    stage_ids: tuple[Identifier, ...] = Field(min_length=1)
    cable_statuses: tuple[CableStatusReference, ...] = ()

    @model_validator(mode="after")
    def validate_target_references(self) -> "RunOutcomeReference":
        if self.stage_ids != tuple(sorted(set(self.stage_ids))):
            raise ValueError("stage references must be unique and ordered")
        cable_ids = tuple(item.cable_id for item in self.cable_statuses)
        if cable_ids != tuple(sorted(set(cable_ids))):
            raise ValueError("cable status references must be unique and ordered")
        return self


class ReportOutcomeReference(CheckedRecord):
    outcome_type: Literal["validation_report"] = "validation_report"
    scenario_id: Identifier
    basis: DiffBasisSnapshot
    report_id: Identifier
    status: ValidationStatus

    @model_validator(mode="after")
    def require_unavailable_report(self) -> "ReportOutcomeReference":
        if self.status is ValidationStatus.VALID:
            raise ValueError("scenario report outcomes must be non-valid")
        return self


DiffOutcomeReference = Annotated[
    RunOutcomeReference | ReportOutcomeReference,
    Field(discriminator="outcome_type"),
]


class DiffMetricCell(FrozenContract):
    scenario_id: Identifier
    source_value: FiniteFloat | None
    source_status: SourceValueStatus
    absolute_delta: FiniteFloat | None
    absolute_status: DeltaStatus
    relative_delta: FiniteFloat | None
    relative_status: DeltaStatus
    diagnostic_codes: tuple[DiagnosticCode, ...] = ()

    @model_validator(mode="after")
    def validate_status_values(self) -> "DiffMetricCell":
        source_available = self.source_status is SourceValueStatus.AVAILABLE
        absolute_available = self.absolute_status is DeltaStatus.AVAILABLE
        relative_available = self.relative_status is DeltaStatus.AVAILABLE
        if source_available != (self.source_value is not None):
            raise ValueError("source value presence must match source status")
        if absolute_available != (self.absolute_delta is not None):
            raise ValueError("absolute delta presence must match absolute status")
        if relative_available != (self.relative_delta is not None):
            raise ValueError("relative delta presence must match relative status")
        if self.diagnostic_codes != tuple(sorted(set(self.diagnostic_codes))):
            raise ValueError("cell diagnostic codes must be unique and ordered")
        return self


class DiffMetricRow(FrozenContract):
    scope: MetricScope
    stage_id: Identifier | None = None
    cable_id: Identifier | None = None
    metric_id: StageMetricId | CableMetricId
    unit: Literal["W", "1", "kg", "s", "dB"]
    cells: tuple[DiffMetricCell, ...] = Field(min_length=2)

    @model_validator(mode="after")
    def validate_scope(self) -> "DiffMetricRow":
        if self.scope is MetricScope.STAGE:
            valid = (
                self.stage_id is not None
                and self.cable_id is None
                and isinstance(self.metric_id, StageMetricId)
            )
        else:
            valid = (
                self.stage_id is None
                and self.cable_id is not None
                and isinstance(self.metric_id, CableMetricId)
            )
        if not valid:
            raise ValueError("scenario metric identity must match its scope")
        return self


class ScenarioDiff(CheckedRecord):
    """Metric values and differences from a chosen baseline scenario."""

    comparison_schema_version: Literal[1] = Field(default=1, title="Schema version")
    comparison_id: Identifier = Field(title="Diff ID")
    created_at_utc: datetime
    engine: EngineIdentity
    project_id: Identifier
    source_artifact_hash: Sha256Digest = Field(title="Source checksum")
    project_fingerprint: Sha256Digest
    project_fingerprint_policy: str = Field(min_length=1, max_length=100)
    scenario_outcomes: tuple[DiffOutcomeReference, ...] = Field(min_length=2)
    baseline_scenario_id: Identifier
    metrics: tuple[DiffMetricRow, ...]
    comparison_status: DiffStatus = Field(title="Status")
    diagnostics: tuple[Diagnostic, ...] = ()
    comparison_fingerprint: Sha256Digest = Field(title="Diff fingerprint")
    comparison_fingerprint_policy: str = Field(
        title="Diff fingerprint policy", min_length=1, max_length=100
    )
    environment: RunEnvironment
    artifact_hash_policy: str = Field(
        title="Checksum policy", min_length=1, max_length=100
    )

    @model_validator(mode="after")
    def validate_comparison(self) -> "ScenarioDiff":
        return self.validate_diff()

    def validate_diff(self) -> "ScenarioDiff":
        if self.created_at_utc.utcoffset() != UTC.utcoffset(self.created_at_utc):
            raise ValueError("scenario diff timestamp must use UTC")
        from cryoopt.contracts.diff_validation import validate_diff

        validate_diff(self)
        return self

    @property
    def diff_id(self) -> str:
        return self.comparison_id

    @property
    def source_checksum(self) -> str:
        return self.source_artifact_hash

    @property
    def status(self) -> DiffStatus:
        return self.comparison_status

    @property
    def diff_fingerprint(self) -> str:
        return self.comparison_fingerprint
