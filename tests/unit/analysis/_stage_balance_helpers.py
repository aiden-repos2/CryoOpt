"""Typed factories for stage-balance analytical tests."""

from cryoopt.analysis.results import ComponentEvaluation, StageCapacityEvaluation
from cryoopt.analysis.stage_balances import evaluate_unranked_stage_balances
from cryoopt.contracts.balances import StageBalance
from cryoopt.contracts.capacity import AccountingClass as ContractAccountingClass
from cryoopt.contracts.contributions import (
    AuthoredSourceReference,
    CapacityAccountingEntry,
    Contribution,
    LedgerEntry,
    ResolvedDataReference,
)
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.heat_sources import OriginKind
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    ContributionStatus,
    RequirementClass,
)
from cryoopt.domain.curves import ConstantCapacity, TemperatureRange
from cryoopt.domain.records import (
    AccountingClass,
    CapacityBasis,
    CapacityRecord,
    CapacitySelection,
)
from cryoopt.domain.system import (
    AnalysisSettings,
    ModelPolicyInputs,
    NodeRole,
    ScenarioInputs,
    SystemInputs,
    ThermalNode,
)

_HASH = f"sha256:{'1' * 64}"


def selection(
    capacity_w: float,
    basis: CapacityBasis = CapacityBasis.TOTAL_HEAT_LIFT,
    accounting: tuple[tuple[str, AccountingClass], ...] = (),
    *,
    screening: bool = False,
) -> CapacitySelection:
    record = CapacityRecord(
        record_id="capacity-record",
        record_version="1.0.0",
        source_conditions=("test",),
        capacity_basis=basis,
        baseline_configuration_id="baseline-config",
        held_constant_conditions=("test",),
        curve=ConstantCapacity(capacity_w, TemperatureRange(1.0, 10.0)),
        content_hash=_HASH,
    )
    return CapacitySelection(
        model_id="SM-CAP-001",
        model_version="1.0.0",
        operating_configuration_id=(
            "screening-config" if screening else "baseline-config"
        ),
        record=record,
        contribution_accounting=accounting,
    )


def scenario(
    capacity_selection: CapacitySelection | None,
    *,
    threshold: float | None = None,
    overrides: tuple[tuple[str, float], ...] = (),
    stage_id: str = "stage-a",
) -> ScenarioInputs:
    return ScenarioInputs(
        scenario_id="test-scenario",
        system=SystemInputs(
            nodes=(
                ThermalNode("ambient", NodeRole.BOUNDARY_RESERVOIR, 300.0, None),
                ThermalNode(
                    stage_id,
                    NodeRole.REFRIGERATED_STAGE,
                    4.0,
                    capacity_selection,
                ),
            ),
            thermal_paths=(),
            cable_assemblies=(),
            heat_sources=(),
        ),
        analysis_settings=AnalysisSettings(threshold, overrides),
        model_policy=ModelPolicyInputs("NUM-001", 1, "1.0.0", ()),
    )


def capacity(
    capacity_selection: CapacitySelection,
    *,
    stage_id: str = "stage-a",
) -> StageCapacityEvaluation:
    configuration_matches = (
        capacity_selection.operating_configuration_id
        == capacity_selection.record.baseline_configuration_id
    )
    curve = capacity_selection.record.curve
    assert isinstance(curve, ConstantCapacity)
    return StageCapacityEvaluation(
        stage_id=stage_id,
        model_id=capacity_selection.model_id,
        model_version=capacity_selection.model_version,
        operating_configuration_id=capacity_selection.operating_configuration_id,
        capacity_basis=capacity_selection.record.capacity_basis,
        baseline_configuration_id=(
            capacity_selection.record.baseline_configuration_id
        ),
        capacity_w=curve.capacity_w,
        calculation_status=CalculationStatus.COMPLETE,
        applicability_status=(
            ApplicabilityStatus.APPLICABLE
            if configuration_matches
            else ApplicabilityStatus.SCREENING_ONLY
        ),
        evidence_status=EvidenceStatus.UNREVIEWED,
        data_reference=ResolvedDataReference(
            record_id=capacity_selection.record.record_id,
            record_version=capacity_selection.record.record_version,
            content_hash=_HASH,
        ),
        diagnostic_codes=(
            () if configuration_matches else ("CAPACITY_SCREENING_ONLY",)
        ),
    )


def local(
    owner_id: str,
    heat_w: float,
    *,
    stage_id: str = "stage-a",
    accounting: ContractAccountingClass | None = None,
    status: ContributionStatus = ContributionStatus.VALID,
    requirement: RequirementClass = RequirementClass.REQUIRED,
) -> Contribution:
    valid = status is ContributionStatus.VALID
    return Contribution(
        contribution_id=f"{owner_id}-load",
        owner_id=owner_id,
        requirement=requirement,
        status=status,
        model_id="SM-FIX-001",
        model_version="1.0.0",
        authored_source=AuthoredSourceReference(
            origin_kind=OriginKind.ENGINEERING_ASSUMPTION,
            source_note="Synthetic analytical test.",
        ),
        receiving_stage_id=stage_id,
        heat_current_w=heat_w if valid else None,
        ledger_entries=(LedgerEntry(node_id=stage_id, signed_heat_w=heat_w),)
        if valid
        else (),
        capacity_accounting=(
            CapacityAccountingEntry(stage_id=stage_id, accounting_class=accounting),
        )
        if accounting is not None
        else (),
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.UNREVIEWED,
        diagnostic_codes=() if valid else ("FIX_POWER_NONFINITE",),
    )


def path(
    owner_id: str,
    stage_signed_w: float,
    *,
    accounting: ContractAccountingClass | None = None,
) -> Contribution:
    magnitude = abs(stage_signed_w)
    hot_id, cold_id = (
        ("ambient", "stage-a")
        if stage_signed_w >= 0.0
        else ("stage-a", "ambient")
    )
    return Contribution(
        contribution_id=f"{owner_id}-path",
        owner_id=owner_id,
        requirement=RequirementClass.REQUIRED,
        status=ContributionStatus.VALID,
        model_id="SM-CND-001",
        model_version="1.0.0",
        data_references=(
            ResolvedDataReference(
                record_id="material-record",
                record_version="1.0.0",
                content_hash=_HASH,
            ),
        ),
        endpoint_node_ids=(hot_id, cold_id),
        heat_current_w=magnitude,
        ledger_entries=(
            LedgerEntry(node_id=hot_id, signed_heat_w=-magnitude),
            LedgerEntry(node_id=cold_id, signed_heat_w=magnitude),
        ),
        capacity_accounting=(
            CapacityAccountingEntry(
                stage_id="stage-a",
                accounting_class=accounting,
            ),
        )
        if accounting is not None
        else (),
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.UNREVIEWED,
    )


def evaluate(
    stage_scenario: ScenarioInputs,
    contributions: tuple[Contribution, ...],
    stage_capacity: StageCapacityEvaluation | None,
) -> tuple[StageBalance, tuple[Diagnostic, ...]]:
    components = ComponentEvaluation(
        contributions=contributions,
        capacities=(stage_capacity,) if stage_capacity is not None else (),
        cables=(),
        diagnostics=(),
    )
    balances, diagnostics = evaluate_unranked_stage_balances(
        stage_scenario, components
    )
    return balances[0], diagnostics
