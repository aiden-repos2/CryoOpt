"""Reproducibility report for two saved runs and their tolerances."""

from datetime import UTC, datetime
from decimal import Context, Decimal, InvalidOperation, localcontext
from enum import StrEnum
from typing import Literal

from pydantic import Field, FiniteFloat, model_validator

from cryoopt.contracts.base import CheckedRecord, FrozenContract
from cryoopt.contracts.identifiers import Identifier, Sha256Digest
from cryoopt.contracts.run import EngineIdentity, RunEnvironment
from cryoopt.version import DOCUMENT_HASH_POLICY


class ReproducibilityStatus(StrEnum):
    EXACT = "exact"
    WITHIN_TOLERANCE = "within_tolerance"
    OUTSIDE_TOLERANCE = "outside_tolerance"
    INCOMPATIBLE = "incompatible"


class ObservationStatus(StrEnum):
    EXACT = "exact"
    WITHIN_TOLERANCE = "within_tolerance"
    OUTSIDE_TOLERANCE = "outside_tolerance"


class QuantityKind(StrEnum):
    POWER = "power"
    MASS = "mass"
    DURATION = "duration"
    ATTENUATION = "attenuation"
    DIMENSIONLESS = "dimensionless"


class ToleranceRule(FrozenContract):
    absolute_tolerance: FiniteFloat = Field(ge=0.0)
    relative_tolerance: FiniteFloat = Field(ge=0.0)


class ReproducibilityTolerancePolicy(FrozenContract):
    policy_id: Identifier
    policy_version: int = Field(ge=1)
    power: ToleranceRule
    mass: ToleranceRule
    duration: ToleranceRule
    attenuation: ToleranceRule
    dimensionless: ToleranceRule

    def rule_for(self, kind: QuantityKind) -> ToleranceRule:
        return {
            QuantityKind.POWER: self.power,
            QuantityKind.MASS: self.mass,
            QuantityKind.DURATION: self.duration,
            QuantityKind.ATTENUATION: self.attenuation,
            QuantityKind.DIMENSIONLESS: self.dimensionless,
        }[kind]


class ReproducedRunReference(CheckedRecord):
    run_id: Identifier
    project_id: Identifier
    scenario_id: Identifier
    project_fingerprint: Sha256Digest
    scenario_fingerprint: Sha256Digest
    result_fingerprint: Sha256Digest
    result_fingerprint_policy: str = Field(min_length=1, max_length=100)
    engine: EngineIdentity
    environment: RunEnvironment


class ReproducibilityObservation(FrozenContract):
    path: str = Field(min_length=1, max_length=10_000)
    quantity_kind: QuantityKind
    unit: Literal["W", "kg", "s", "dB", "1"]
    baseline_value: FiniteFloat
    candidate_value: FiniteFloat
    absolute_error_decimal: str = Field(min_length=1, max_length=800)
    tolerance_limit_decimal: str = Field(min_length=1, max_length=800)
    status: ObservationStatus

    @model_validator(mode="after")
    def validate_observation(self) -> "ReproducibilityObservation":
        expected_unit = {
            QuantityKind.POWER: "W",
            QuantityKind.MASS: "kg",
            QuantityKind.DURATION: "s",
            QuantityKind.ATTENUATION: "dB",
            QuantityKind.DIMENSIONLESS: "1",
        }[self.quantity_kind]
        if self.unit != expected_unit:
            raise ValueError("observation unit must match its quantity kind")
        try:
            error = Decimal(self.absolute_error_decimal)
            limit = Decimal(self.tolerance_limit_decimal)
        except InvalidOperation as exc:
            raise ValueError("observation errors must be decimal numbers") from exc
        if not error.is_finite() or not limit.is_finite() or min(error, limit) < 0:
            raise ValueError("observation errors must be finite and nonnegative")
        expected = (
            ObservationStatus.EXACT
            if error == 0
            else ObservationStatus.WITHIN_TOLERANCE
            if error <= limit
            else ObservationStatus.OUTSIDE_TOLERANCE
        )
        if self.status is not expected:
            raise ValueError("observation status must match its error and tolerance")
        return self


class ReproducibilityMismatch(FrozenContract):
    path: str = Field(min_length=1, max_length=10_000)
    baseline_value_json: str | None = Field(default=None, max_length=10_000)
    candidate_value_json: str | None = Field(default=None, max_length=10_000)

    @model_validator(mode="after")
    def require_difference(self) -> "ReproducibilityMismatch":
        if self.baseline_value_json == self.candidate_value_json:
            raise ValueError("mismatch values must differ")
        return self


class ReproducibilityReport(CheckedRecord):
    reproducibility_schema_version: Literal[1] = 1
    report_id: Identifier
    created_at_utc: datetime
    baseline: ReproducedRunReference
    candidate: ReproducedRunReference
    tolerance_policy: ReproducibilityTolerancePolicy
    status: ReproducibilityStatus
    observations: tuple[ReproducibilityObservation, ...] = ()
    compatibility_mismatches: tuple[ReproducibilityMismatch, ...] = ()
    nonnumeric_mismatches: tuple[ReproducibilityMismatch, ...] = ()
    artifact_hash_policy: str = Field(
        title="Checksum policy", min_length=1, max_length=100
    )

    @model_validator(mode="after")
    def validate_report(self) -> "ReproducibilityReport":
        if self.created_at_utc.utcoffset() != UTC.utcoffset(self.created_at_utc):
            raise ValueError("reproducibility timestamp must use UTC")
        if self.artifact_hash_policy != DOCUMENT_HASH_POLICY:
            raise ValueError("unsupported reproducibility file checksum policy")
        for values, label in (
            (self.observations, "observations"),
            (self.compatibility_mismatches, "compatibility mismatches"),
            (self.nonnumeric_mismatches, "nonnumeric mismatches"),
        ):
            paths = tuple(item.path for item in values)
            if paths != tuple(sorted(set(paths))):
                raise ValueError(f"reproducibility {label} must be unique and ordered")
        for observation in self.observations:
            _validate_observation_evidence(observation, self.tolerance_policy)
        _validate_report_status(self)
        return self


def _validate_observation_evidence(
    observation: ReproducibilityObservation,
    policy: ReproducibilityTolerancePolicy,
) -> None:
    with localcontext(Context(prec=28)):
        baseline = Decimal.from_float(observation.baseline_value)
        candidate = Decimal.from_float(observation.candidate_value)
        expected_error = abs(baseline - candidate)
        rule = policy.rule_for(observation.quantity_kind)
        expected_limit = Decimal.from_float(rule.absolute_tolerance) + (
            Decimal.from_float(rule.relative_tolerance)
            * max(abs(baseline), abs(candidate))
        )
    if Decimal(observation.absolute_error_decimal) != expected_error:
        raise ValueError("observation error contradicts its numeric values")
    if Decimal(observation.tolerance_limit_decimal) != expected_limit:
        raise ValueError("observation limit contradicts its tolerance policy")


def _validate_report_status(report: ReproducibilityReport) -> None:
    compatibility = bool(report.compatibility_mismatches)
    exact_identity = (
        report.baseline.result_fingerprint == report.candidate.result_fingerprint
    )
    outside = bool(report.nonnumeric_mismatches) or any(
        item.status is ObservationStatus.OUTSIDE_TOLERANCE
        for item in report.observations
    )
    numerical_change = any(
        item.status is ObservationStatus.WITHIN_TOLERANCE
        for item in report.observations
    )
    if compatibility:
        expected = ReproducibilityStatus.INCOMPATIBLE
        if report.observations or report.nonnumeric_mismatches:
            raise ValueError("incompatible reports cannot include result differences")
    elif exact_identity:
        expected = ReproducibilityStatus.EXACT
        if outside or numerical_change:
            raise ValueError("exact result identities require exact observations")
    elif outside:
        expected = ReproducibilityStatus.OUTSIDE_TOLERANCE
    elif numerical_change:
        expected = ReproducibilityStatus.WITHIN_TOLERANCE
    else:
        raise ValueError("different result identities require explicit evidence")
    if report.status is not expected:
        raise ValueError("reproducibility status must match its evidence")


__all__ = [
    "ObservationStatus",
    "QuantityKind",
    "ReproducedRunReference",
    "ReproducibilityMismatch",
    "ReproducibilityObservation",
    "ReproducibilityReport",
    "ReproducibilityStatus",
    "ReproducibilityTolerancePolicy",
    "ToleranceRule",
]
