"""Tabular projection of the stage contributor ranking."""

from cryoopt.analysis.stage_contributors import (
    StageContributorBreakdown,
    StageContributorRow,
    rank_stage_contributors,
)
from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.csv_encoding import CsvFile, encode_csv, joined_cell, numeric_cell

_COLUMNS = (
    "run_id",
    "result_fingerprint",
    "stage_id",
    "known_heat_in_subtotal_w",
    "known_heat_out_subtotal_w",
    "required_contributions_complete",
    "stage_calculation_status",
    "stage_applicability_status",
    "stage_evidence_status",
    "stage_feasibility_status",
    "stage_diagnostic_codes",
    "contribution_id",
    "owner_id",
    "model_id",
    "model_version",
    "requirement",
    "status",
    "direction",
    "incoming_rank",
    "signed_heat_w",
    "applicability_status",
    "evidence_status",
    "diagnostic_codes",
)


def stage_contributors_csv(run: AnalysisRun) -> CsvFile:
    rows = tuple(
        _row(run, breakdown, row)
        for breakdown in rank_stage_contributors(run)
        for row in breakdown.rows
    )
    return CsvFile("stage_contributors.csv", encode_csv(_COLUMNS, rows))


def _row(
    run: AnalysisRun,
    breakdown: StageContributorBreakdown,
    row: StageContributorRow,
) -> tuple[str, ...]:
    stage = breakdown.stage
    contribution = row.contribution
    return (
        run.run_id,
        run.result_fingerprint,
        stage.stage_id,
        numeric_cell(stage.known_heat_in_subtotal_w),
        numeric_cell(stage.known_heat_out_subtotal_w),
        str(breakdown.required_contributions_complete).lower(),
        stage.calculation_status.value,
        stage.applicability_status.value,
        stage.evidence_status.value,
        stage.feasibility_status.value,
        joined_cell(stage.diagnostic_codes),
        contribution.contribution_id,
        contribution.owner_id,
        contribution.model_id,
        contribution.model_version,
        contribution.requirement.value,
        contribution.status.value,
        row.direction,
        numeric_cell(row.incoming_rank),
        numeric_cell(row.signed_heat_w),
        contribution.applicability_status.value,
        contribution.evidence_status.value,
        joined_cell(contribution.diagnostic_codes),
    )
