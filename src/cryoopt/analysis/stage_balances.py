"""Balance heat at each stage before ranking the bottlenecks."""

from cryoopt.analysis.results import ComponentEvaluation, StageCapacityEvaluation
from cryoopt.analysis.stage_accounting import evaluate_capacity_balance
from cryoopt.analysis.stage_balance_diagnostics import (
    aggregation_diagnostics,
    ordered_stage_diagnostics,
)
from cryoopt.analysis.stage_ledger import StageLedgerEvaluation, evaluate_stage_ledger
from cryoopt.analysis.stage_ratings import evaluate_stage_rating
from cryoopt.contracts.balances import StageBalance
from cryoopt.contracts.contributions import Contribution
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    ContributionStatus,
    RequirementClass,
)
from cryoopt.domain.system import NodeRole, ScenarioInputs, ThermalNode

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


def evaluate_unranked_stage_balances(
    scenario: ScenarioInputs,
    components: ComponentEvaluation,
) -> tuple[tuple[StageBalance, ...], tuple[Diagnostic, ...]]:
    """Aggregate independent component results without assigning bottleneck ranks."""
    capacities = _capacities_by_stage(components.capacities)
    overrides = dict(scenario.analysis_settings.stage_reserve_overrides)
    balances: list[StageBalance] = []
    diagnostics: list[Diagnostic] = []
    stages = sorted(
        (
            node
            for node in scenario.system.nodes
            if node.role is NodeRole.REFRIGERATED_STAGE
        ),
        key=lambda node: node.node_id,
    )
    for stage in stages:
        stage_capacities = capacities.get(stage.node_id, ())
        capacity = stage_capacities[0] if len(stage_capacities) == 1 else None
        threshold = overrides.get(
            stage.node_id, scenario.analysis_settings.reserve_threshold
        )
        balance, issues = _evaluate_stage(
            stage,
            components,
            capacity,
            threshold,
            duplicate_capacity=len(stage_capacities) > 1,
        )
        balances.append(balance)
        diagnostics.extend(issues)
    return tuple(balances), ordered_stage_diagnostics(diagnostics)


def _evaluate_stage(
    stage: ThermalNode,
    components: ComponentEvaluation,
    capacity: StageCapacityEvaluation | None,
    reserve_threshold: float | None,
    *,
    duplicate_capacity: bool,
) -> tuple[StageBalance, tuple[Diagnostic, ...]]:
    ledger = evaluate_stage_ledger(stage.node_id, components.contributions)
    balance = evaluate_capacity_balance(stage, capacity, ledger)
    applicability = _stage_applicability(ledger, capacity)
    evidence = _stage_evidence(ledger, capacity)
    rating = evaluate_stage_rating(
        balance,
        ledger.heating_required_w,
        applicability,
        reserve_threshold,
    )
    diagnostics = aggregation_diagnostics(
        stage,
        ledger,
        balance,
        rating,
        capacity,
        duplicate_capacity,
    )
    diagnostic_codes = {
        code
        for item in ledger.contributions
        if _contribution_affects_result(item)
        for code in item.diagnostic_codes
    }
    if capacity is not None:
        diagnostic_codes.update(capacity.diagnostic_codes)
    diagnostic_codes.update(item.code for item in diagnostics)
    calculation_complete = (
        ledger.signed_balance_w is not None
        and balance.signed_balance_w is not None
        and balance.required_w is not None
        and not ledger.numeric_failure
        and not balance.numeric_failure
        and not rating.numeric_failure
        and not duplicate_capacity
    )
    return StageBalance(
        stage_id=stage.node_id,
        known_heat_in_subtotal_w=ledger.known_heat_in_w,
        known_heat_out_subtotal_w=ledger.known_heat_out_w,
        gross_heat_in_w=ledger.gross_heat_in_w,
        gross_heat_out_w=ledger.gross_heat_out_w,
        signed_balance_w=ledger.signed_balance_w,
        cooling_required_w=ledger.cooling_required_w,
        heating_required_w=ledger.heating_required_w,
        capacity_comparison_balance_w=balance.signed_balance_w,
        capacity_required_w=balance.required_w,
        capacity_w=balance.capacity_w,
        capacity_basis=balance.basis,
        capacity_provenance=balance.provenance,
        margin_w=rating.margin_w,
        utilization=rating.utilization,
        reserve_fraction=rating.reserve_fraction,
        reserve_threshold=reserve_threshold,
        reserve_status=rating.reserve_status,
        bottleneck_rank=None,
        contribution_ids=tuple(
            sorted({item.contribution_id for item in ledger.contributions})
        ),
        calculation_status=(
            CalculationStatus.COMPLETE
            if calculation_complete
            else CalculationStatus.INCOMPLETE
        ),
        applicability_status=applicability,
        evidence_status=evidence,
        feasibility_status=rating.feasibility_status,
        diagnostic_codes=tuple(sorted(diagnostic_codes)),
    ), diagnostics


def _stage_applicability(
    ledger: StageLedgerEvaluation,
    capacity: StageCapacityEvaluation | None,
) -> ApplicabilityStatus:
    statuses = [
        item.applicability_status
        for item in ledger.contributions
        if _contribution_affects_result(item)
    ]
    if capacity is not None:
        statuses.append(capacity.applicability_status)
    return max(
        statuses or [ApplicabilityStatus.APPLICABLE],
        key=lambda status: _APPLICABILITY_ORDER[status],
    )


def _stage_evidence(
    ledger: StageLedgerEvaluation,
    capacity: StageCapacityEvaluation | None,
) -> EvidenceStatus:
    statuses = [
        item.evidence_status
        for item in ledger.contributions
        if _contribution_affects_result(item)
    ]
    statuses.append(
        capacity.evidence_status
        if capacity is not None
        else EvidenceStatus.NOT_ASSESSED
    )
    return min(statuses, key=lambda status: _EVIDENCE_ORDER[status])


def _contribution_affects_result(contribution: Contribution) -> bool:
    return (
        contribution.requirement is RequirementClass.REQUIRED
        or contribution.status is ContributionStatus.VALID
    )


def _capacities_by_stage(
    capacities: tuple[StageCapacityEvaluation, ...],
) -> dict[str, tuple[StageCapacityEvaluation, ...]]:
    result: dict[str, list[StageCapacityEvaluation]] = {}
    for capacity in capacities:
        result.setdefault(capacity.stage_id, []).append(capacity)
    return {
        stage_id: tuple(sorted(items, key=lambda item: item.model_id))
        for stage_id, items in result.items()
    }
