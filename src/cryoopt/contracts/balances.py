"""Immutable stage and system thermal-balance results."""

from pydantic import Field, FiniteFloat, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.capacity import CapacityBasis
from cryoopt.contracts.contributions import ResolvedDataReference
from cryoopt.contracts.diagnostics import DiagnosticCode
from cryoopt.contracts.identifiers import Identifier, ModelId, Version
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
    ReserveStatus,
)


class CapacityResultProvenance(FrozenContract):
    model_id: ModelId
    model_version: Version
    operating_configuration_id: Identifier
    baseline_configuration_id: Identifier
    data_reference: ResolvedDataReference


class StageBalance(FrozenContract):
    stage_id: Identifier
    known_heat_in_subtotal_w: FiniteFloat | None = Field(ge=0.0)
    known_heat_out_subtotal_w: FiniteFloat | None = Field(ge=0.0)
    gross_heat_in_w: FiniteFloat | None = Field(default=None, ge=0.0)
    gross_heat_out_w: FiniteFloat | None = Field(default=None, ge=0.0)
    signed_balance_w: FiniteFloat | None = None
    cooling_required_w: FiniteFloat | None = Field(default=None, ge=0.0)
    heating_required_w: FiniteFloat | None = Field(default=None, ge=0.0)
    capacity_comparison_balance_w: FiniteFloat | None = Field(
        default=None, title="Signed load on the capacity basis (W)"
    )
    capacity_required_w: FiniteFloat | None = Field(default=None, ge=0.0)
    capacity_w: FiniteFloat | None = Field(default=None, ge=0.0)
    capacity_basis: CapacityBasis | None = None
    capacity_provenance: CapacityResultProvenance | None = None
    margin_w: FiniteFloat | None = None
    utilization: FiniteFloat | None = Field(default=None, ge=0.0)
    reserve_fraction: FiniteFloat | None = None
    reserve_threshold: FiniteFloat | None = Field(default=None, ge=0.0, lt=1.0)
    reserve_status: ReserveStatus
    bottleneck_rank: int | None = Field(default=None, ge=1)
    contribution_ids: tuple[Identifier, ...] = ()
    calculation_status: CalculationStatus
    applicability_status: ApplicabilityStatus
    evidence_status: EvidenceStatus
    feasibility_status: FeasibilityStatus
    diagnostic_codes: tuple[DiagnosticCode, ...] = ()

    @model_validator(mode="after")
    def validate_result_state(self) -> "StageBalance":
        from cryoopt.contracts.stage_balance_validation import validate_stage_balance

        validate_stage_balance(self)
        return self

    @property
    def capacity_balance_w(self) -> float | None:
        return self.capacity_comparison_balance_w


class SystemBalance(FrozenContract):
    stage_ids: tuple[Identifier, ...] = Field(min_length=1)
    primary_bottleneck_stage_id: Identifier | None = None
    boundary_residual_w: FiniteFloat | None = None
    conservation_tolerance_w: FiniteFloat = Field(ge=0.0)
    calculation_status: CalculationStatus
    applicability_status: ApplicabilityStatus
    evidence_status: EvidenceStatus
    feasibility_status: FeasibilityStatus
    diagnostic_codes: tuple[DiagnosticCode, ...] = ()

    @model_validator(mode="after")
    def validate_result_state(self) -> "SystemBalance":
        from cryoopt.contracts.system_balance_validation import validate_system_balance

        validate_system_balance(self)
        return self
