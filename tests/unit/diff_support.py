"""Build small sets of scenario outcomes for tests."""

from cryoopt.analysis.diff_models import (
    ComparableScenario,
    DiffBasis,
    EngineBasis,
)
from cryoopt.contracts.balances import (
    CapacityResultProvenance,
    StageBalance,
    SystemBalance,
)
from cryoopt.contracts.capacity import CapacityBasis
from cryoopt.contracts.contributions import ResolvedDataReference
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
    ReserveStatus,
)


def basis(**changes: object) -> DiffBasis:
    values: dict[str, object] = {
        "project_id": "project-1",
        "source_checksum": f"sha256:{'1' * 64}",
        "project_fingerprint": f"sha256:{'2' * 64}",
        "fingerprint_policy": "cryoopt-input-v1",
        "engine": EngineBasis("0.1.0", "build-1"),
        "model_versions": (("SM-BAL-001", "1.0.0"),),
        "catalog_manifests": (),
        "numerical_policy_id": "NUM-001",
        "numerical_policy_version": 1,
        "physical_constants_version": "1.0.0",
    }
    values.update(changes)
    return DiffBasis(**values)  # type: ignore[arg-type]


def positive_stage(
    stage_id: str = "stage-a",
    *,
    load_w: float = 4.0,
    capacity_w: float = 10.0,
) -> StageBalance:
    margin = capacity_w - load_w
    return StageBalance(
        stage_id=stage_id,
        known_heat_in_subtotal_w=load_w,
        known_heat_out_subtotal_w=0.0,
        gross_heat_in_w=load_w,
        gross_heat_out_w=0.0,
        signed_balance_w=load_w,
        cooling_required_w=load_w,
        heating_required_w=0.0,
        capacity_comparison_balance_w=load_w,
        capacity_required_w=load_w,
        capacity_w=capacity_w,
        capacity_basis=CapacityBasis.TOTAL_HEAT_LIFT,
        capacity_provenance=_provenance(stage_id),
        margin_w=margin,
        utilization=load_w / capacity_w,
        reserve_fraction=margin / capacity_w,
        reserve_status=ReserveStatus.NOT_CONFIGURED,
        bottleneck_rank=1,
        calculation_status=CalculationStatus.COMPLETE,
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.UNREVIEWED,
        feasibility_status=(
            FeasibilityStatus.INFEASIBLE if margin < 0.0 else FeasibilityStatus.FEASIBLE
        ),
    )


def scenario(
    scenario_id: str,
    *,
    stage_id: str = "stage-a",
    load_w: float = 4.0,
    capacity_w: float = 10.0,
    diff_basis: DiffBasis | None = None,
) -> ComparableScenario:
    stage = positive_stage(stage_id, load_w=load_w, capacity_w=capacity_w)
    return ComparableScenario(
        scenario_id=scenario_id,
        basis=diff_basis or basis(),
        stage_balances=(stage,),
        system_balance=SystemBalance(
            stage_ids=(stage_id,),
            primary_bottleneck_stage_id=stage_id,
            boundary_residual_w=0.0,
            conservation_tolerance_w=0.0,
            calculation_status=CalculationStatus.COMPLETE,
            applicability_status=ApplicabilityStatus.APPLICABLE,
            evidence_status=EvidenceStatus.UNREVIEWED,
            feasibility_status=stage.feasibility_status,
        ),
    )


def screening_scenario(scenario_id: str) -> ComparableScenario:
    stage = positive_stage().model_dump()
    stage.update(
        capacity_provenance=_provenance("stage-a", screening=True),
        utilization=None,
        reserve_fraction=None,
        reserve_status=ReserveStatus.UNAVAILABLE,
        bottleneck_rank=None,
        applicability_status=ApplicabilityStatus.SCREENING_ONLY,
        feasibility_status=FeasibilityStatus.UNAVAILABLE,
        diagnostic_codes=("CAPACITY_SCREENING_ONLY",),
    )
    stage_balance = StageBalance.model_validate(stage)
    return ComparableScenario(
        scenario_id=scenario_id,
        basis=basis(),
        stage_balances=(stage_balance,),
        system_balance=SystemBalance(
            stage_ids=("stage-a",),
            primary_bottleneck_stage_id=None,
            boundary_residual_w=0.0,
            conservation_tolerance_w=0.0,
            calculation_status=CalculationStatus.COMPLETE,
            applicability_status=ApplicabilityStatus.SCREENING_ONLY,
            evidence_status=EvidenceStatus.UNREVIEWED,
            feasibility_status=FeasibilityStatus.UNAVAILABLE,
            diagnostic_codes=("CAPACITY_SCREENING_ONLY",),
        ),
    )


def heating_scenario(
    scenario_id: str, *, heat_w: float, capacity_w: float = 10.0
) -> ComparableScenario:
    stage_id = "stage-a"
    stage = StageBalance(
        stage_id=stage_id,
        known_heat_in_subtotal_w=0.0,
        known_heat_out_subtotal_w=heat_w,
        gross_heat_in_w=0.0,
        gross_heat_out_w=heat_w,
        signed_balance_w=-heat_w,
        cooling_required_w=0.0,
        heating_required_w=heat_w,
        capacity_comparison_balance_w=-heat_w,
        capacity_required_w=0.0,
        capacity_w=capacity_w,
        capacity_basis=CapacityBasis.TOTAL_HEAT_LIFT,
        capacity_provenance=_provenance(stage_id),
        margin_w=None,
        utilization=None,
        reserve_fraction=None,
        reserve_status=ReserveStatus.UNAVAILABLE,
        bottleneck_rank=None,
        calculation_status=CalculationStatus.COMPLETE,
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.UNREVIEWED,
        feasibility_status=FeasibilityStatus.HEATING_REQUIRED,
        diagnostic_codes=("HEATING_REQUIRED_FOR_SETPOINT",),
    )
    return ComparableScenario(
        scenario_id=scenario_id,
        basis=basis(),
        stage_balances=(stage,),
        system_balance=SystemBalance(
            stage_ids=(stage_id,),
            primary_bottleneck_stage_id=None,
            boundary_residual_w=0.0,
            conservation_tolerance_w=0.0,
            calculation_status=CalculationStatus.COMPLETE,
            applicability_status=ApplicabilityStatus.APPLICABLE,
            evidence_status=EvidenceStatus.UNREVIEWED,
            feasibility_status=FeasibilityStatus.HEATING_REQUIRED,
        ),
    )


def _provenance(stage_id: str, *, screening: bool = False) -> CapacityResultProvenance:
    operating_id = f"configuration-{stage_id}"
    baseline_id = f"baseline-{stage_id}" if screening else operating_id
    return CapacityResultProvenance(
        model_id="SM-CAP-001",
        model_version="1.0.0",
        operating_configuration_id=operating_id,
        baseline_configuration_id=baseline_id,
        data_reference=ResolvedDataReference(
            record_id=f"capacity-{stage_id}",
            record_version="1.0.0",
            content_hash=f"sha256:{'3' * 64}",
        ),
    )
