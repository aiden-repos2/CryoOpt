"""Finalize cross-stage statuses, conservation, and bottleneck ranking."""

from cryoopt.analysis.edge_conservation import reconcile_passive_edges
from cryoopt.contracts.balances import StageBalance, SystemBalance
from cryoopt.contracts.contributions import Contribution
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    ContributionStatus,
    FeasibilityStatus,
    RequirementClass,
)
from cryoopt.contracts.system_balance_validation import validate_balance_collection

_APPLICABILITY_ORDER = {
    ApplicabilityStatus.APPLICABLE: 0,
    ApplicabilityStatus.SCREENING_ONLY: 1,
    ApplicabilityStatus.OUT_OF_DOMAIN: 2,
}
_EVIDENCE_ORDER = {
    EvidenceStatus.NOT_ASSESSED: 0,
    EvidenceStatus.UNREVIEWED: 1,
    EvidenceStatus.VERIFIED: 2,
    EvidenceStatus.VALIDATED: 3,
}


def finalize_system_balance(
    stages: tuple[StageBalance, ...],
    contributions: tuple[Contribution, ...],
) -> tuple[tuple[StageBalance, ...], SystemBalance, tuple[Diagnostic, ...]]:
    """Produce the immutable system result after independent stage evaluation."""
    ordered_stages = tuple(sorted(stages, key=lambda item: item.stage_id))
    if not ordered_stages:
        raise ValueError("system balance requires at least one refrigerated stage")
    if len({stage.stage_id for stage in ordered_stages}) != len(ordered_stages):
        raise ValueError("system balance stage IDs must be unique")

    edge = reconcile_passive_edges(contributions)
    applicability = _aggregate_applicability(ordered_stages, contributions)
    evidence = _aggregate_evidence(ordered_stages, contributions)
    complete = edge.complete and all(
        stage.calculation_status is CalculationStatus.COMPLETE
        for stage in ordered_stages
    )
    calculation = (
        CalculationStatus.COMPLETE if complete else CalculationStatus.INCOMPLETE
    )
    feasibility = _aggregate_feasibility(
        ordered_stages, calculation, applicability
    )
    ranked_stages, primary = _rank_stages(
        ordered_stages, calculation, applicability
    )
    diagnostic_codes = tuple(
        sorted(
            {
                *edge.diagnostic_codes,
                *(
                    code
                    for stage in ranked_stages
                    for code in stage.diagnostic_codes
                ),
            }
        )
    )
    system = SystemBalance(
        stage_ids=tuple(stage.stage_id for stage in ranked_stages),
        primary_bottleneck_stage_id=primary,
        boundary_residual_w=edge.residual_w,
        conservation_tolerance_w=edge.tolerance_w,
        calculation_status=calculation,
        applicability_status=applicability,
        evidence_status=evidence,
        feasibility_status=feasibility,
        diagnostic_codes=diagnostic_codes,
    )
    validate_balance_collection(ranked_stages, system)
    diagnostics = tuple(
        sorted(
            edge.diagnostics,
            key=lambda item: (item.path, item.code, item.object_id or ""),
        )
    )
    return ranked_stages, system, diagnostics


def _aggregate_applicability(
    stages: tuple[StageBalance, ...], contributions: tuple[Contribution, ...]
) -> ApplicabilityStatus:
    statuses = [stage.applicability_status for stage in stages]
    statuses.extend(
        item.applicability_status
        for item in contributions
        if _participates_in_result(item)
    )
    return max(statuses, key=lambda status: _APPLICABILITY_ORDER[status])


def _aggregate_evidence(
    stages: tuple[StageBalance, ...], contributions: tuple[Contribution, ...]
) -> EvidenceStatus:
    statuses = [stage.evidence_status for stage in stages]
    statuses.extend(
        item.evidence_status
        for item in contributions
        if _participates_in_result(item)
    )
    return min(statuses, key=lambda status: _EVIDENCE_ORDER[status])


def _aggregate_feasibility(
    stages: tuple[StageBalance, ...],
    calculation: CalculationStatus,
    applicability: ApplicabilityStatus,
) -> FeasibilityStatus:
    if (
        calculation is CalculationStatus.INCOMPLETE
        or applicability is not ApplicabilityStatus.APPLICABLE
    ):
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


def _rank_stages(
    stages: tuple[StageBalance, ...],
    calculation: CalculationStatus,
    applicability: ApplicabilityStatus,
) -> tuple[tuple[StageBalance, ...], str | None]:
    ranks: dict[str, int] = {}
    primary: str | None = None
    if (
        calculation is CalculationStatus.COMPLETE
        and applicability is ApplicabilityStatus.APPLICABLE
    ):
        eligible = sorted(
            (stage for stage in stages if _rank_eligible(stage)),
            key=_rank_key,
        )
        ranks = {stage.stage_id: rank for rank, stage in enumerate(eligible, 1)}
        primary = eligible[0].stage_id if eligible else None
    ranked = tuple(
        stage.model_copy(update={"bottleneck_rank": ranks.get(stage.stage_id)})
        for stage in stages
    )
    return ranked, primary


def _rank_eligible(stage: StageBalance) -> bool:
    return (
        stage.calculation_status is CalculationStatus.COMPLETE
        and stage.applicability_status is ApplicabilityStatus.APPLICABLE
        and stage.capacity_w is not None
        and stage.capacity_w > 0.0
        and stage.heating_required_w == 0.0
        and stage.reserve_fraction is not None
    )


def _rank_key(stage: StageBalance) -> tuple[float, str]:
    assert stage.reserve_fraction is not None
    return stage.reserve_fraction, stage.stage_id


def _participates_in_result(contribution: Contribution) -> bool:
    return (
        contribution.status is ContributionStatus.VALID
        or contribution.requirement is RequirementClass.REQUIRED
    )
