"""Stage and system thermal-balance result records."""

from pydantic import Field, FiniteFloat

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.capacity import CapacityBasis
from cryoopt.contracts.diagnostics import DiagnosticCode
from cryoopt.contracts.identifiers import Identifier
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
    ReserveStatus,
)


class StageBalance(FrozenContract):
    stage_id: Identifier
    known_heat_in_subtotal_w: FiniteFloat = Field(ge=0.0)
    known_heat_out_subtotal_w: FiniteFloat = Field(ge=0.0)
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

    @property
    def capacity_balance_w(self) -> float | None:
        return self.capacity_comparison_balance_w


class SystemBalance(FrozenContract):
    stage_ids: tuple[Identifier, ...] = Field(min_length=1)
    boundary_residual_w: FiniteFloat | None = None
    conservation_tolerance_w: FiniteFloat = Field(ge=0.0)
    calculation_status: CalculationStatus
    applicability_status: ApplicabilityStatus
    evidence_status: EvidenceStatus
    feasibility_status: FeasibilityStatus
    diagnostic_codes: tuple[DiagnosticCode, ...] = ()
