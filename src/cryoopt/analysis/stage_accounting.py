"""Select the heat load that the cooling curve covers."""

from dataclasses import dataclass

from cryoopt.analysis.results import StageCapacityEvaluation
from cryoopt.analysis.stage_ledger import StageLedgerEvaluation, finite_sum
from cryoopt.contracts.balances import CapacityResultProvenance
from cryoopt.contracts.capacity import CapacityBasis
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    ContributionStatus,
)
from cryoopt.domain.system import ThermalNode


@dataclass(frozen=True, slots=True)
class CapacityBalance:
    capacity_w: float | None
    basis: CapacityBasis | None
    provenance: CapacityResultProvenance | None
    signed_balance_w: float | None
    required_w: float | None
    applicability: ApplicabilityStatus
    evidence: EvidenceStatus
    accounting_issue: str | None = None
    numeric_failure: bool = False


def evaluate_capacity_balance(
    stage: ThermalNode,
    capacity: StageCapacityEvaluation | None,
    ledger: StageLedgerEvaluation,
) -> CapacityBalance:
    if capacity is None:
        return CapacityBalance(
            None,
            None,
            None,
            None,
            None,
            ApplicabilityStatus.APPLICABLE,
            EvidenceStatus.NOT_ASSESSED,
        )
    basis = CapacityBasis(capacity.capacity_basis.value)
    provenance = CapacityResultProvenance(
        model_id=capacity.model_id,
        model_version=capacity.model_version,
        operating_configuration_id=capacity.operating_configuration_id,
        baseline_configuration_id=capacity.baseline_configuration_id,
        data_reference=capacity.data_reference,
    )
    issue = _accounting_issue(stage, ledger, basis)
    balance_w: float | None = None
    numeric_failure = False
    capacity_complete = (
        capacity.calculation_status is CalculationStatus.COMPLETE
        and capacity.capacity_w is not None
    )
    if issue is None and capacity_complete and ledger.signed_balance_w is not None:
        balance_w = _capacity_balance(stage.node_id, ledger, basis)
        numeric_failure = balance_w is None
    return CapacityBalance(
        capacity_w=capacity.capacity_w,
        basis=basis,
        provenance=provenance,
        signed_balance_w=balance_w,
        required_w=max(balance_w, 0.0) if balance_w is not None else None,
        applicability=capacity.applicability_status,
        evidence=capacity.evidence_status,
        accounting_issue=issue,
        numeric_failure=numeric_failure,
    )


def _accounting_issue(
    stage: ThermalNode,
    ledger: StageLedgerEvaluation,
    basis: CapacityBasis,
) -> str | None:
    selection = stage.capacity
    if selection is None or selection.record.capacity_basis.value != basis.value:
        return "capacity selection and evaluated basis do not match"
    pairs = selection.contribution_accounting
    stage_entries = tuple(
        entry
        for contribution in ledger.contributions
        for entry in contribution.capacity_accounting
        if entry.stage_id == stage.node_id
    )
    if basis is CapacityBasis.TOTAL_HEAT_LIFT:
        if pairs or stage_entries:
            return "total-heat-lift capacity cannot classify contributions"
        return None
    owner_ids = tuple(owner_id for owner_id, _ in pairs)
    if len(owner_ids) != len(set(owner_ids)):
        return "incremental capacity contains duplicate owner classifications"
    mapping = dict(pairs)
    located_owners = {item.owner_id for item in ledger.contributions}
    if set(mapping) - located_owners:
        return "incremental capacity classifies an owner outside the stage ledger"
    for contribution in ledger.contributions:
        if contribution.status is not ContributionStatus.VALID:
            continue
        expected = mapping.get(contribution.owner_id)
        entries = tuple(
            entry
            for entry in contribution.capacity_accounting
            if entry.stage_id == stage.node_id
        )
        if expected is None or len(entries) != 1:
            return "every valid stage contribution requires one classification"
        if entries[0].accounting_class.value != expected.value:
            return "capacity classification disagrees with the selected accounting"
    return None


def _capacity_balance(
    stage_id: str,
    ledger: StageLedgerEvaluation,
    basis: CapacityBasis,
) -> float | None:
    if basis is CapacityBasis.TOTAL_HEAT_LIFT:
        return ledger.signed_balance_w
    values = (
        next(
            entry.signed_heat_w
            for entry in contribution.ledger_entries
            if entry.node_id == stage_id
        )
        for contribution in ledger.contributions
        if contribution.status is ContributionStatus.VALID
        and any(
            entry.stage_id == stage_id
            and entry.accounting_class.value == "incremental_external"
            for entry in contribution.capacity_accounting
        )
    )
    return finite_sum(values)
