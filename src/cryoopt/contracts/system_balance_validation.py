"""Cross-stage and system thermal-balance result validation."""

from cryoopt.contracts.balances import StageBalance, SystemBalance
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
)


def validate_system_balance(system: SystemBalance) -> None:
    if system.stage_ids != tuple(sorted(set(system.stage_ids))):
        raise ValueError("stage IDs must be unique and sorted")
    if system.diagnostic_codes != tuple(sorted(set(system.diagnostic_codes))):
        raise ValueError("diagnostic codes must be unique and sorted")
    if (
        system.primary_bottleneck_stage_id is not None
        and system.primary_bottleneck_stage_id not in system.stage_ids
    ):
        raise ValueError("primary bottleneck must identify a system stage")
    conserved = (
        system.boundary_residual_w is not None
        and abs(system.boundary_residual_w) <= system.conservation_tolerance_w
    )
    if system.calculation_status is CalculationStatus.COMPLETE and not conserved:
        raise ValueError("complete system result requires a conserved edge ledger")
    if (
        system.calculation_status is CalculationStatus.COMPLETE
        and system.applicability_status is ApplicabilityStatus.OUT_OF_DOMAIN
    ):
        raise ValueError("out-of-domain system result cannot be complete")
    if (
        not conserved
        and system.boundary_residual_w is not None
        and "EDGE_LEDGER_CONSERVATION_FAILED" not in system.diagnostic_codes
    ):
        raise ValueError("nonconserved system result requires its diagnostic code")
    unavailable = system.feasibility_status is FeasibilityStatus.UNAVAILABLE
    if system.calculation_status is CalculationStatus.INCOMPLETE:
        if not unavailable or not system.diagnostic_codes:
            raise ValueError(
                "incomplete system requires unavailable feasibility and cause"
            )
        if system.primary_bottleneck_stage_id is not None:
            raise ValueError("incomplete system cannot identify a bottleneck")
    elif system.applicability_status is ApplicabilityStatus.APPLICABLE:
        if unavailable:
            raise ValueError("complete applicable system must establish feasibility")
    else:
        if not unavailable:
            raise ValueError("inapplicable system result cannot establish feasibility")
        if system.primary_bottleneck_stage_id is not None:
            raise ValueError("inapplicable system cannot identify a bottleneck")


def validate_balance_collection(
    stages: tuple[StageBalance, ...], system: SystemBalance
) -> None:
    if tuple(stage.stage_id for stage in stages) != system.stage_ids:
        raise ValueError("stage balances must match the ordered system stage IDs")
    _validate_aggregate_statuses(stages, system)
    _validate_bottlenecks(stages, system)


def _validate_aggregate_statuses(
    stages: tuple[StageBalance, ...], system: SystemBalance
) -> None:
    applicability_order = {
        ApplicabilityStatus.APPLICABLE: 0,
        ApplicabilityStatus.SCREENING_ONLY: 1,
        ApplicabilityStatus.OUT_OF_DOMAIN: 2,
    }
    stage_applicability = max(
        (stage.applicability_status for stage in stages),
        key=lambda status: applicability_order[status],
    )
    if applicability_order[system.applicability_status] < applicability_order[
        stage_applicability
    ]:
        raise ValueError("system applicability cannot be stronger than any stage")
    evidence_order = {
        EvidenceStatus.NOT_ASSESSED: 0,
        EvidenceStatus.UNREVIEWED: 1,
        EvidenceStatus.VERIFIED: 2,
        EvidenceStatus.VALIDATED: 3,
    }
    weakest_stage_evidence = min(
        (stage.evidence_status for stage in stages),
        key=lambda status: evidence_order[status],
    )
    if evidence_order[system.evidence_status] > evidence_order[weakest_stage_evidence]:
        raise ValueError("system evidence cannot be stronger than any stage")
    if any(
        stage.calculation_status is CalculationStatus.INCOMPLETE for stage in stages
    ) and system.calculation_status is not CalculationStatus.INCOMPLETE:
        raise ValueError("an incomplete stage requires an incomplete system")
    if system.calculation_status is CalculationStatus.INCOMPLETE:
        return
    expected = _stage_feasibility(stages, system.applicability_status)
    if system.feasibility_status is not expected:
        raise ValueError("system feasibility does not follow stage precedence")


def _stage_feasibility(
    stages: tuple[StageBalance, ...], applicability: ApplicabilityStatus
) -> FeasibilityStatus:
    if applicability is not ApplicabilityStatus.APPLICABLE:
        return FeasibilityStatus.UNAVAILABLE
    statuses = {stage.feasibility_status for stage in stages}
    for status in (
        FeasibilityStatus.INFEASIBLE,
        FeasibilityStatus.HEATING_REQUIRED,
        FeasibilityStatus.INDETERMINATE_ZERO_CAPACITY,
    ):
        if status in statuses:
            return status
    return FeasibilityStatus.FEASIBLE


def _validate_bottlenecks(
    stages: tuple[StageBalance, ...], system: SystemBalance
) -> None:
    if (
        system.calculation_status is not CalculationStatus.COMPLETE
        or system.applicability_status is not ApplicabilityStatus.APPLICABLE
    ):
        if any(stage.bottleneck_rank is not None for stage in stages):
            raise ValueError("unavailable system result cannot contain stage ranks")
        if system.primary_bottleneck_stage_id is not None:
            raise ValueError("unavailable system result cannot identify a bottleneck")
        return
    eligible = [stage for stage in stages if _is_bottleneck_eligible(stage)]
    ranked = sorted(eligible, key=_bottleneck_key)
    for expected_rank, stage in enumerate(ranked, start=1):
        if stage.bottleneck_rank != expected_rank:
            raise ValueError("bottleneck ranks must order reserve then stage ID")
    ineligible = [stage for stage in stages if stage not in eligible]
    if any(stage.bottleneck_rank is not None for stage in ineligible):
        raise ValueError("ineligible stage cannot contain a bottleneck rank")
    expected_primary = ranked[0].stage_id if ranked else None
    if system.primary_bottleneck_stage_id != expected_primary:
        raise ValueError("primary bottleneck must match the stage ranked first")


def _is_bottleneck_eligible(stage: StageBalance) -> bool:
    return (
        stage.calculation_status is CalculationStatus.COMPLETE
        and stage.applicability_status is ApplicabilityStatus.APPLICABLE
        and stage.capacity_w is not None
        and stage.capacity_w > 0.0
        and stage.heating_required_w == 0.0
    )


def _bottleneck_key(stage: StageBalance) -> tuple[float, str]:
    assert stage.reserve_fraction is not None
    return stage.reserve_fraction, stage.stage_id
