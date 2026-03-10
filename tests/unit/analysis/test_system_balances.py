from math import isclose

import pytest
from pydantic import BaseModel

from cryoopt.analysis.system_balances import finalize_system_balance
from cryoopt.contracts.balances import CapacityResultProvenance, StageBalance
from cryoopt.contracts.capacity import CapacityBasis
from cryoopt.contracts.contributions import (
    AuthoredSourceReference,
    Contribution,
    LedgerEntry,
    ResolvedDataReference,
)
from cryoopt.contracts.heat_sources import OriginKind
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    ContributionStatus,
    FeasibilityStatus,
    RequirementClass,
    ReserveStatus,
)


def _provenance(stage_id: str) -> CapacityResultProvenance:
    return CapacityResultProvenance(
        model_id="SM-CAP-001",
        model_version="1.0.0",
        operating_configuration_id=f"configuration-{stage_id}",
        baseline_configuration_id=f"configuration-{stage_id}",
        data_reference=ResolvedDataReference(
            record_id=f"capacity-{stage_id}",
            record_version="1.0.0",
            content_hash=f"sha256:{'1' * 64}",
        ),
    )


def _positive_stage(
    stage_id: str,
    *,
    load_w: float = 4.0,
    capacity_w: float = 10.0,
    rank: int | None = 1,
    evidence: EvidenceStatus = EvidenceStatus.VERIFIED,
) -> StageBalance:
    margin_w = capacity_w - load_w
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
        margin_w=margin_w,
        utilization=load_w / capacity_w,
        reserve_fraction=margin_w / capacity_w,
        reserve_status=ReserveStatus.NOT_CONFIGURED,
        bottleneck_rank=rank,
        contribution_ids=(f"load-{stage_id}",),
        calculation_status=CalculationStatus.COMPLETE,
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=evidence,
        feasibility_status=(
            FeasibilityStatus.INFEASIBLE
            if margin_w < 0.0
            else FeasibilityStatus.FEASIBLE
        ),
    )


def _heating_stage(stage_id: str) -> StageBalance:
    return StageBalance(
        stage_id=stage_id,
        known_heat_in_subtotal_w=0.0,
        known_heat_out_subtotal_w=2.0,
        gross_heat_in_w=0.0,
        gross_heat_out_w=2.0,
        signed_balance_w=-2.0,
        cooling_required_w=0.0,
        heating_required_w=2.0,
        capacity_comparison_balance_w=-2.0,
        capacity_required_w=0.0,
        capacity_w=10.0,
        capacity_basis=CapacityBasis.TOTAL_HEAT_LIFT,
        capacity_provenance=_provenance(stage_id),
        reserve_status=ReserveStatus.UNAVAILABLE,
        contribution_ids=(f"path-{stage_id}",),
        calculation_status=CalculationStatus.COMPLETE,
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.VERIFIED,
        feasibility_status=FeasibilityStatus.HEATING_REQUIRED,
        diagnostic_codes=("HEATING_REQUIRED_FOR_SETPOINT",),
    )


def _passive(
    contribution_id: str,
    heat_w: float = 2.0,
    *,
    requirement: RequirementClass = RequirementClass.REQUIRED,
    status: ContributionStatus = ContributionStatus.VALID,
    applicability: ApplicabilityStatus = ApplicabilityStatus.APPLICABLE,
    evidence: EvidenceStatus = EvidenceStatus.VERIFIED,
    diagnostic_codes: tuple[str, ...] = (),
    cold_node_id: str = "stage-a",
) -> Contribution:
    ledger_entries = (
        (
            LedgerEntry(node_id="boundary-hot", signed_heat_w=-heat_w),
            LedgerEntry(node_id=cold_node_id, signed_heat_w=heat_w),
        )
        if status is ContributionStatus.VALID
        else ()
    )
    return Contribution(
        contribution_id=contribution_id,
        owner_id=f"owner-{contribution_id}",
        requirement=requirement,
        status=status,
        model_id="SM-CND-001",
        model_version="1.0.0",
        authored_source=AuthoredSourceReference(
            origin_kind=OriginKind.ENGINEERING_ASSUMPTION,
            source_note="Synthetic system-balance test edge.",
        ),
        endpoint_node_ids=("boundary-hot", cold_node_id),
        heat_current_w=heat_w if status is ContributionStatus.VALID else None,
        ledger_entries=ledger_entries,
        applicability_status=applicability,
        evidence_status=evidence,
        diagnostic_codes=diagnostic_codes,
    )


def _unchecked_ledger(
    contribution: Contribution, entries: tuple[LedgerEntry, ...]
) -> Contribution:
    return BaseModel.model_copy(
        contribution, update={"ledger_entries": entries}
    )


def test_finalizer_reconciles_and_assigns_deterministic_ranks() -> None:
    stage_a = _positive_stage("stage-a", load_w=8.0, rank=2)
    stage_b = _positive_stage("stage-b", load_w=4.0, rank=1)

    stages, system, diagnostics = finalize_system_balance(
        (stage_b, stage_a), (_passive("edge-a", 2.96e-3),)
    )

    assert tuple(stage.stage_id for stage in stages) == ("stage-a", "stage-b")
    assert tuple(stage.bottleneck_rank for stage in stages) == (1, 2)
    assert system.primary_bottleneck_stage_id == "stage-a"
    assert system.boundary_residual_w == 0.0
    assert system.conservation_tolerance_w == pytest.approx(2.96e-15)
    assert system.calculation_status is CalculationStatus.COMPLETE
    assert system.feasibility_status is FeasibilityStatus.FEASIBLE
    assert diagnostics == ()


def test_infeasible_stage_has_precedence_and_heating_stage_is_not_ranked() -> None:
    overloaded = _positive_stage("stage-a", load_w=12.0, rank=None)
    heating = _heating_stage("stage-b")

    stages, system, _ = finalize_system_balance((heating, overloaded), ())

    assert tuple(stage.bottleneck_rank for stage in stages) == (1, None)
    assert system.primary_bottleneck_stage_id == "stage-a"
    assert system.feasibility_status is FeasibilityStatus.INFEASIBLE


def test_equal_reserve_tie_breaks_by_stage_id() -> None:
    stage_a = _positive_stage("stage-a", rank=None)
    stage_b = _positive_stage("stage-b", rank=None)

    stages, system, _ = finalize_system_balance((stage_b, stage_a), ())

    assert tuple(stage.bottleneck_rank for stage in stages) == (1, 2)
    assert system.primary_bottleneck_stage_id == "stage-a"


def test_invalid_required_boundary_edge_propagates_root_cause() -> None:
    invalid = _passive(
        "edge-invalid",
        status=ContributionStatus.INVALID,
        applicability=ApplicabilityStatus.OUT_OF_DOMAIN,
        evidence=EvidenceStatus.NOT_ASSESSED,
        diagnostic_codes=("CND_PROPERTY_OUT_OF_DOMAIN",),
        cold_node_id="boundary-cold",
    )

    stages, system, diagnostics = finalize_system_balance(
        (_positive_stage("stage-a"),), (invalid,)
    )

    assert stages[0].bottleneck_rank is None
    assert system.boundary_residual_w is None
    assert system.calculation_status is CalculationStatus.INCOMPLETE
    assert system.applicability_status is ApplicabilityStatus.OUT_OF_DOMAIN
    assert system.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert system.feasibility_status is FeasibilityStatus.UNAVAILABLE
    assert system.diagnostic_codes == ("CND_PROPERTY_OUT_OF_DOMAIN",)
    assert diagnostics == ()


def test_optional_contribution_status_depends_on_whether_value_participates() -> None:
    unavailable = _passive(
        "edge-unavailable",
        requirement=RequirementClass.OPTIONAL,
        status=ContributionStatus.UNAVAILABLE_OPTIONAL,
        applicability=ApplicabilityStatus.OUT_OF_DOMAIN,
        evidence=EvidenceStatus.NOT_ASSESSED,
        diagnostic_codes=("OPTIONAL_EDGE_UNAVAILABLE",),
        cold_node_id="boundary-cold",
    )
    stage = _positive_stage("stage-a")

    _, unaffected, _ = finalize_system_balance((stage,), (unavailable,))

    assert unaffected.calculation_status is CalculationStatus.COMPLETE
    assert unaffected.applicability_status is ApplicabilityStatus.APPLICABLE
    assert unaffected.evidence_status is EvidenceStatus.VERIFIED

    participating = _passive(
        "edge-screening",
        requirement=RequirementClass.OPTIONAL,
        applicability=ApplicabilityStatus.SCREENING_ONLY,
        evidence=EvidenceStatus.NOT_ASSESSED,
        cold_node_id="boundary-cold",
    )
    stages, screened, _ = finalize_system_balance((stage,), (participating,))

    assert stages[0].bottleneck_rank is None
    assert screened.calculation_status is CalculationStatus.COMPLETE
    assert screened.applicability_status is ApplicabilityStatus.SCREENING_ONLY
    assert screened.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert screened.feasibility_status is FeasibilityStatus.UNAVAILABLE


def test_nonconserved_edge_returns_owned_diagnostic_and_clears_ranks() -> None:
    edge = _passive("edge-corrupt")
    edge = _unchecked_ledger(
        edge,
        (
            LedgerEntry(node_id="boundary-hot", signed_heat_w=-2.0),
            LedgerEntry(node_id="stage-a", signed_heat_w=2.1),
        ),
    )

    stages, system, diagnostics = finalize_system_balance(
        (_positive_stage("stage-a"),), (edge,)
    )

    assert stages[0].bottleneck_rank is None
    assert isclose(system.boundary_residual_w or 0.0, 0.1)
    assert system.conservation_tolerance_w == pytest.approx(2.1e-12)
    assert system.calculation_status is CalculationStatus.INCOMPLETE
    assert system.diagnostic_codes == ("EDGE_LEDGER_CONSERVATION_FAILED",)
    assert tuple(item.code for item in diagnostics) == (
        "EDGE_LEDGER_CONSERVATION_FAILED",
    )


def test_passive_reconciliation_reports_numeric_overflow() -> None:
    edge = _passive("edge-overflow", 1.0e308)
    edge = _unchecked_ledger(
        edge,
        (
            LedgerEntry(node_id="boundary-hot", signed_heat_w=1.0e308),
            LedgerEntry(node_id="stage-a", signed_heat_w=1.0e308),
        ),
    )

    stages, system, diagnostics = finalize_system_balance(
        (_positive_stage("stage-a"),), (edge,)
    )

    assert stages[0].bottleneck_rank is None
    assert system.boundary_residual_w is None
    assert system.calculation_status is CalculationStatus.INCOMPLETE
    assert system.diagnostic_codes == ("BALANCE_NUMERIC_INVALID",)
    assert tuple(item.code for item in diagnostics) == ("BALANCE_NUMERIC_INVALID",)


def test_large_valid_edges_cancel_contribution_by_contribution() -> None:
    first = _passive("edge-huge-a", 1.0e308)
    second = _passive("edge-huge-b", 1.0e308)

    _, system, diagnostics = finalize_system_balance(
        (_positive_stage("stage-a"),), (first, second)
    )

    assert system.boundary_residual_w == 0.0
    assert system.conservation_tolerance_w == pytest.approx(1.0e296)
    assert system.calculation_status is CalculationStatus.COMPLETE
    assert diagnostics == ()
