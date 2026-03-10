"""Typed outcomes from independent component evaluation."""

from dataclasses import dataclass

from cryoopt.contracts.balances import StageBalance, SystemBalance
from cryoopt.contracts.contributions import Contribution, ResolvedDataReference
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import ApplicabilityStatus, CalculationStatus
from cryoopt.contracts.system_balance_validation import validate_balance_collection
from cryoopt.domain.cables import CableAssembly
from cryoopt.domain.records import CapacityBasis
from cryoopt.physics.cables import CableEvaluation


@dataclass(frozen=True, slots=True)
class StageCapacityEvaluation:
    stage_id: str
    model_id: str
    model_version: str
    operating_configuration_id: str
    capacity_basis: CapacityBasis
    baseline_configuration_id: str
    capacity_w: float | None
    calculation_status: CalculationStatus
    applicability_status: ApplicabilityStatus
    evidence_status: EvidenceStatus
    data_reference: ResolvedDataReference
    diagnostic_codes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class EvaluatedCable:
    inputs: CableAssembly
    result: CableEvaluation | None


@dataclass(frozen=True, slots=True)
class ComponentEvaluation:
    contributions: tuple[Contribution, ...]
    capacities: tuple[StageCapacityEvaluation, ...]
    cables: tuple[EvaluatedCable, ...]
    diagnostics: tuple[Diagnostic, ...]


@dataclass(frozen=True, slots=True)
class BalanceEvaluation:
    stage_balances: tuple[StageBalance, ...]
    system_balance: SystemBalance
    diagnostics: tuple[Diagnostic, ...]

    def __post_init__(self) -> None:
        validate_balance_collection(self.stage_balances, self.system_balance)
        if self.diagnostics != ordered_diagnostics(self.diagnostics):
            raise ValueError("balance diagnostics must use deterministic ordering")


@dataclass(frozen=True, slots=True)
class ThermalBudgetEvaluation:
    components: ComponentEvaluation
    balances: BalanceEvaluation
    diagnostics: tuple[Diagnostic, ...]

    def __post_init__(self) -> None:
        expected = ordered_diagnostics(
            self.components.diagnostics, self.balances.diagnostics
        )
        if self.diagnostics != expected:
            raise ValueError("thermal-budget diagnostics must merge nested results")


def ordered_diagnostics(
    *groups: tuple[Diagnostic, ...],
) -> tuple[Diagnostic, ...]:
    return tuple(
        sorted(
            (diagnostic for group in groups for diagnostic in group),
            key=lambda item: (item.path, item.code, item.object_id or ""),
        )
    )
