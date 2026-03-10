"""Pure aggregation of contribution records at one refrigerated stage."""

from collections.abc import Iterable
from dataclasses import dataclass
from math import fsum, isfinite

from cryoopt.contracts.contributions import Contribution
from cryoopt.contracts.status import ContributionStatus, RequirementClass


@dataclass(frozen=True, slots=True)
class StageLedgerEvaluation:
    contributions: tuple[Contribution, ...]
    known_heat_in_w: float | None
    known_heat_out_w: float | None
    gross_heat_in_w: float | None
    gross_heat_out_w: float | None
    signed_balance_w: float | None
    cooling_required_w: float | None
    heating_required_w: float | None
    required_contributions_complete: bool
    numeric_failure: bool


def evaluate_stage_ledger(
    stage_id: str, contributions: tuple[Contribution, ...]
) -> StageLedgerEvaluation:
    located = tuple(
        sorted(
            (item for item in contributions if touches_stage(item, stage_id)),
            key=lambda item: item.contribution_id,
        )
    )
    signed_entries = tuple(
        _stage_entry(item, stage_id)
        for item in located
        if item.status is ContributionStatus.VALID
    )
    heat_in = finite_sum(value for value in signed_entries if value >= 0.0)
    heat_out = finite_sum(-value for value in signed_entries if value < 0.0)
    required_complete = all(
        item.requirement is not RequirementClass.REQUIRED
        or item.status is ContributionStatus.VALID
        for item in located
    )
    if heat_in is None or heat_out is None:
        return StageLedgerEvaluation(
            located, None, None, None, None, None, None, None,
            required_complete, True,
        )
    if not required_complete:
        return StageLedgerEvaluation(
            located, heat_in, heat_out, None, None, None, None, None,
            False, False,
        )
    signed_balance = finite_sum((heat_in, -heat_out))
    if signed_balance is None:
        return StageLedgerEvaluation(
            located, heat_in, heat_out, None, None, None, None, None,
            True, True,
        )
    return StageLedgerEvaluation(
        contributions=located,
        known_heat_in_w=heat_in,
        known_heat_out_w=heat_out,
        gross_heat_in_w=heat_in,
        gross_heat_out_w=heat_out,
        signed_balance_w=signed_balance,
        cooling_required_w=max(signed_balance, 0.0),
        heating_required_w=max(-signed_balance, 0.0),
        required_contributions_complete=True,
        numeric_failure=False,
    )


def touches_stage(contribution: Contribution, stage_id: str) -> bool:
    return (
        contribution.receiving_stage_id == stage_id
        or stage_id in contribution.endpoint_node_ids
    )


def finite_sum(values: Iterable[float]) -> float | None:
    try:
        result = fsum(values)
    except (OverflowError, ValueError):
        return None
    return result if isfinite(result) else None


def _stage_entry(contribution: Contribution, stage_id: str) -> float:
    return next(
        item.signed_heat_w
        for item in contribution.ledger_entries
        if item.node_id == stage_id
    )
