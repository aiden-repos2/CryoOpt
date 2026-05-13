"""Read-only rankings of known incoming heat from an existing stage ledger."""

from dataclasses import dataclass, replace
from typing import Literal

from cryoopt.analysis.stage_ledger import touches_stage
from cryoopt.contracts.balances import StageBalance
from cryoopt.contracts.contributions import Contribution
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.status import ContributionStatus, RequirementClass


@dataclass(frozen=True, slots=True)
class StageContributorRow:
    """One unchanged ledger term; incoming ranks are ordinal, not heat shares."""

    contribution: Contribution
    signed_heat_w: float | None
    direction: Literal["incoming", "outgoing", "zero", "unavailable"]
    incoming_rank: int | None


@dataclass(frozen=True, slots=True)
class StageContributorBreakdown:
    """Known terms; required completeness does not imply valid capacity or totals."""

    stage: StageBalance
    rows: tuple[StageContributorRow, ...]
    required_contributions_complete: bool


def rank_stage_contributors(
    run: AnalysisRun, stage_id: str | None = None
) -> tuple[StageContributorBreakdown, ...]:
    """Rank positive deposits in W; retain outgoing, zero, and unavailable rows.

    Ranks use unrounded heat, then contribution ID for exact ties. Missing required
    inputs flag a known-input-only breakdown; totals and percentages are not inferred.
    Rows describe the full ledger, independent of the cooling curve basis.
    Stage order follows the run. An unknown refrigerated-stage ID raises ValueError.
    """
    stages = tuple(
        stage
        for stage in run.stage_balances
        if stage_id is None or stage.stage_id == stage_id
    )
    if stage_id is not None and not stages:
        raise ValueError(f"unknown refrigerated stage: {stage_id}")
    return tuple(_breakdown(stage, run.contributions) for stage in stages)


def _breakdown(
    stage: StageBalance, contributions: tuple[Contribution, ...]
) -> StageContributorBreakdown:
    located = tuple(
        item for item in contributions if touches_stage(item, stage.stage_id)
    )
    rows = sorted((_row(stage.stage_id, item) for item in located), key=_row_order)
    return StageContributorBreakdown(
        stage=stage,
        rows=tuple(
            replace(row, incoming_rank=index if row.direction == "incoming" else None)
            for index, row in enumerate(rows, start=1)
        ),
        required_contributions_complete=all(
            item.requirement is not RequirementClass.REQUIRED
            or item.status is ContributionStatus.VALID
            for item in located
        ),
    )


def _row(stage_id: str, contribution: Contribution) -> StageContributorRow:
    if contribution.status is not ContributionStatus.VALID:
        return StageContributorRow(contribution, None, "unavailable", None)
    signed_heat = next(
        item.signed_heat_w
        for item in contribution.ledger_entries
        if item.node_id == stage_id
    )
    direction: Literal["incoming", "outgoing", "zero", "unavailable"] = (
        "incoming" if signed_heat > 0.0 else "outgoing" if signed_heat < 0.0 else "zero"
    )
    return StageContributorRow(contribution, signed_heat, direction, None)


def _row_order(row: StageContributorRow) -> tuple[int, float, str]:
    group = ("incoming", "outgoing", "zero", "unavailable").index(row.direction)
    magnitude = abs(row.signed_heat_w) if row.signed_heat_w is not None else 0.0
    return group, -magnitude, row.contribution.contribution_id


__all__ = [
    "StageContributorBreakdown",
    "StageContributorRow",
    "rank_stage_contributors",
]
