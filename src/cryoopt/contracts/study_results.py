"""Save optional study results alongside the thermal ledger."""

from typing import Annotated, Literal

from pydantic import Field, FiniteFloat

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.heat_sources import OriginKind
from cryoopt.contracts.identifiers import Identifier, ModelId, Version
from cryoopt.contracts.immutable_mapping import FrozenMapping
from cryoopt.contracts.study_cost import CostLineItem
from cryoopt.contracts.study_fit import FitFamily

ReserveThreshold = Annotated[FiniteFloat, Field(ge=0.0, lt=1.0)]


class PackageOutcome(FrozenContract):
    state: Literal["available", "unavailable", "out_of_domain", "failed"]
    reason: str | None = Field(default=None, max_length=1000)


class DeviceStudyResult(FrozenContract):
    outcome: PackageOutcome
    model_id: ModelId
    model_version: Version
    qubit_frequency_hz: FiniteFloat | None = None
    readout_frequency_hz: FiniteFloat | None = None
    max_excited_population: FiniteFloat | None = None
    max_readout_occupation: FiniteFloat | None = None
    qubit_temperature_k: FiniteFloat | None = None
    readout_temperature_k: FiniteFloat | None = None
    excited_population: FiniteFloat | None = None
    readout_occupation: FiniteFloat | None = None
    qubit_limit_k: FiniteFloat | None = None
    readout_limit_k: FiniteFloat | None = None
    qubit_budget_met: bool | None = None
    readout_budget_met: bool | None = None


class FitPrediction(FrozenContract):
    point_id: Identifier
    observed_temperature_k: FiniteFloat
    predicted_temperature_k: FiniteFloat
    residual_k: FiniteFloat
    role: Literal["calibration", "holdout"]


class CandidateFitResult(FrozenContract):
    family: str = Field(min_length=1, max_length=60)
    outcome: PackageOutcome
    coefficients: FrozenMapping[str, FiniteFloat] = Field(default_factory=dict)
    coefficient_units: FrozenMapping[str, str] = Field(default_factory=dict)
    calibration_ids: tuple[Identifier, ...] = ()
    holdout_ids: tuple[Identifier, ...] = ()
    predictions: tuple[FitPrediction, ...] = ()
    calibration_rmse_k: FiniteFloat | None = None
    holdout_mae_k: FiniteFloat | None = None
    holdout_rmse_k: FiniteFloat | None = None
    holdout_max_error_k: FiniteFloat | None = None


class FitStudyResult(FrozenContract):
    outcome: PackageOutcome
    model_id: ModelId
    model_version: Version
    dataset_id: Identifier
    dataset_version: Version
    installation_id: Identifier
    operating_configuration_id: Identifier
    operating_state_id: Identifier
    target_stage_id: Identifier
    load_reference: str = Field(min_length=1, max_length=300)
    load_zero_reference: str = Field(min_length=1, max_length=1000)
    declared_domain_si: FrozenMapping[str, FiniteFloat] = Field(default_factory=dict)
    candidates: tuple[CandidateFitResult, ...] = ()
    accepted_family: FitFamily | None = None
    intended_use: str | None = Field(default=None, max_length=1000)
    predeclared_holdout_threshold_status: (
        Literal["met", "not_met", "indeterminate"] | None
    ) = None


class CirculationStudyResult(FrozenContract):
    outcome: PackageOutcome
    applicability: Literal["applicable", "screening_only", "out_of_domain"]
    model_id: ModelId
    model_version: Version
    heat_load_w: FiniteFloat | None = None
    mxc_temperature_k: FiniteFloat | None = None
    inlet_temperature_k: FiniteFloat | None = None
    required_flow_mol_s: FiniteFloat | None = None
    available_flow_limit_mol_s: FiniteFloat | None = None
    flow_limit_met: bool | None = None
    reference_flow_mol_s: FiniteFloat | None = None
    reference_crossing_k: FiniteFloat | None = None
    reference_crossing_status: Literal[
        "not_requested",
        "available",
        "screening_only",
        "zero_load",
        "out_of_domain",
        "unavailable",
        "failed",
    ] = "not_requested"
    reference_crossing_reason: str | None = Field(default=None, max_length=1000)


class EnvelopeConstraintResult(FrozenContract):
    constraint_id: Identifier
    outcome: PackageOutcome
    lower_limit_k: FiniteFloat | None = None
    upper_limit_k: FiniteFloat | None = None
    limit_met_at_operating_point: bool | None = None
    binding: bool = False


class EnvelopeStudyResult(FrozenContract):
    outcome: PackageOutcome
    feasibility_status: Literal["feasible", "empty", "unavailable", "out_of_domain"]
    applicability: Literal["applicable", "screening_only"]
    model_id: ModelId
    model_version: Version
    study_lower_k: FiniteFloat
    study_upper_k: FiniteFloat
    feasible_lower_k: FiniteFloat | None = None
    feasible_upper_k: FiniteFloat | None = None
    constraints: tuple[EnvelopeConstraintResult, ...] = ()
    binding_constraint_ids: tuple[Identifier, ...] = ()
    upper_branch_unbounded: bool = False


class CostStudyResult(FrozenContract):
    outcome: PackageOutcome
    model_id: ModelId
    model_version: Version
    currency: str = Field(min_length=3, max_length=12)
    price_year: int = Field(ge=1900, le=2200)
    horizon_years: FiniteFloat
    equipment_power_w: FiniteFloat | None = None
    equipment_power_source: OriginKind | None = None
    equipment_power_note: str | None = None
    operating_hours_per_year: FiniteFloat | None = None
    tariff_per_kwh: FiniteFloat | None = None
    line_items: tuple[CostLineItem, ...] = ()
    capital_total: FiniteFloat | None = None
    annual_electricity: FiniteFloat | None = None
    annual_maintenance: FiniteFloat | None = None
    annual_helium: FiniteFloat | None = None
    annual_operating_total: FiniteFloat | None = None
    ownership_total: FiniteFloat | None = None
    missing_categories: tuple[str, ...] = ()


class OperatingCaseResult(FrozenContract):
    case_id: Identifier
    workload_id: Identifier
    kind: Literal["nominal", "adverse", "other"]
    required_for_decision: bool
    required_channels: FrozenMapping[Identifier, int] = Field(default_factory=dict)
    available_channels: FrozenMapping[Identifier, int] = Field(default_factory=dict)
    channel_requirements_met: bool | None = None
    thermal_limits_met: bool | None = None
    study_constraints_met: FrozenMapping[Identifier, bool | None] = Field(
        default_factory=dict
    )
    required_reserve_thresholds: (
        FrozenMapping[Identifier, ReserveThreshold | None] | None
    ) = None
    overall_requirements_met: bool | None = None
    smallest_stage_margin_w: FiniteFloat | None = None


class StudyResults(FrozenContract):
    device: DeviceStudyResult | None = None
    fit: FitStudyResult | None = None
    circulation: CirculationStudyResult | None = None
    envelope: EnvelopeStudyResult | None = None
    cost: CostStudyResult | None = None
    operating_case: OperatingCaseResult | None = None
