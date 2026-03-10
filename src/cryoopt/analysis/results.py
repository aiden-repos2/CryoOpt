"""Typed outcomes from independent component evaluation."""

from dataclasses import dataclass

from cryoopt.contracts.contributions import Contribution, ResolvedDataReference
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import ApplicabilityStatus, CalculationStatus
from cryoopt.domain.cables import CableAssembly
from cryoopt.domain.records import CapacityBasis
from cryoopt.physics.cables import CableEvaluation


@dataclass(frozen=True, slots=True)
class StageCapacityEvaluation:
    stage_id: str
    model_id: str
    model_version: str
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
