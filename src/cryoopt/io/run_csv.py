"""Write the saved run as CSV tables."""

from cryoopt.contracts.cable_results import CableAssemblyResult
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.io.csv_encoding import (
    CsvFile,
    contract_cell,
    encode_csv,
    joined_cell,
    numeric_cell,
)
from cryoopt.io.run_csv_details import detail_csv_files
from cryoopt.io.study_csv import study_csv_file


def run_csv_files(run: AnalysisRun) -> tuple[CsvFile, ...]:
    files = (_summary(run), _stages(run), _cables(run), *detail_csv_files(run))
    if isinstance(run, AnalysisRunV2):
        files += (study_csv_file(run),)
    return tuple(sorted(files, key=lambda item: item.name))


def _summary(run: AnalysisRun) -> CsvFile:
    columns = (
        "run_schema_version",
        "run_id",
        "created_at_utc",
        "project_id",
        "scenario_id",
        "source_artifact_hash",
        "project_fingerprint",
        "project_fingerprint_policy",
        "scenario_fingerprint",
        "scenario_fingerprint_policy",
        "result_fingerprint",
        "result_fingerprint_policy",
        "artifact_hash",
        "artifact_hash_policy",
        "package_version",
        "build_id",
        "numerical_policy_id",
        "numerical_policy_version",
        "physical_constants_version",
        "python_version",
        "platform",
        "locale",
        "dependencies",
        "calculation_status",
        "applicability_status",
        "evidence_status",
        "feasibility_status",
    )
    row = (
        str(run.run_schema_version),
        run.run_id,
        run.created_at_utc.isoformat(),
        run.input.project_id,
        run.input.scenario_id,
        run.input.source_checksum,
        run.input.project_fingerprint,
        run.input.project_fingerprint_policy,
        run.input.input_fingerprint,
        run.input.fingerprint_policy,
        run.result_fingerprint,
        run.result_fingerprint_policy,
        run.checksum,
        run.artifact_hash_policy,
        run.engine.package_version,
        run.engine.build_id or "",
        run.numerical_policy.policy_id,
        str(run.numerical_policy.policy_version),
        run.numerical_policy.physical_constants_version,
        run.environment.python_version,
        run.environment.platform,
        run.environment.locale or "",
        joined_cell(run.environment.dependencies),
        run.status.calculation_status.value,
        run.status.applicability_status.value,
        run.status.evidence_status.value,
        run.status.feasibility_status.value,
    )
    return CsvFile("run_summary.csv", encode_csv(columns, (row,)))


def _stages(run: AnalysisRun) -> CsvFile:
    columns = (
        "run_id",
        "stage_id",
        "known_heat_in_subtotal_w",
        "known_heat_out_subtotal_w",
        "gross_heat_in_w",
        "gross_heat_out_w",
        "signed_balance_w",
        "cooling_required_w",
        "heating_required_w",
        "capacity_comparison_balance_w",
        "capacity_required_w",
        "capacity_w",
        "capacity_basis",
        "margin_w",
        "utilization",
        "reserve_fraction",
        "reserve_threshold",
        "reserve_status",
        "bottleneck_rank",
        "contribution_ids",
        "calculation_status",
        "applicability_status",
        "evidence_status",
        "feasibility_status",
        "diagnostic_codes",
        "capacity_provenance_json",
    )
    rows = tuple(
        (
            run.run_id,
            item.stage_id,
            numeric_cell(item.known_heat_in_subtotal_w),
            numeric_cell(item.known_heat_out_subtotal_w),
            numeric_cell(item.gross_heat_in_w),
            numeric_cell(item.gross_heat_out_w),
            numeric_cell(item.signed_balance_w),
            numeric_cell(item.cooling_required_w),
            numeric_cell(item.heating_required_w),
            numeric_cell(item.capacity_balance_w),
            numeric_cell(item.capacity_required_w),
            numeric_cell(item.capacity_w),
            item.capacity_basis.value if item.capacity_basis else "",
            numeric_cell(item.margin_w),
            numeric_cell(item.utilization),
            numeric_cell(item.reserve_fraction),
            numeric_cell(item.reserve_threshold),
            item.reserve_status.value,
            numeric_cell(item.bottleneck_rank),
            joined_cell(item.contribution_ids),
            item.calculation_status.value,
            item.applicability_status.value,
            item.evidence_status.value,
            item.feasibility_status.value,
            joined_cell(item.diagnostic_codes),
            contract_cell(item.capacity_provenance),
        )
        for item in run.stage_balances
    )
    return CsvFile("stages.csv", encode_csv(columns, rows))


def _cables(run: AnalysisRun) -> CsvFile:
    columns = (
        "run_id",
        "cable_id",
        "model_id",
        "model_version",
        "contribution_ids",
        "calculation_status",
        "applicability_status",
        "evidence_status",
        "mass_kg",
        "delay_s",
        "attenuation_db",
        "attenuation_basis",
        "input_power_w",
        "output_power_w",
        "lost_power_w",
        "diagnostic_codes",
    )
    rows = tuple(_cable_row(run, item) for item in run.cable_results)
    return CsvFile("cables.csv", encode_csv(columns, rows))


def _cable_row(run: AnalysisRun, item: CableAssemblyResult) -> tuple[str, ...]:
    trade = item.trade
    return (
        run.run_id,
        item.cable_id,
        item.model_id,
        item.model_version,
        joined_cell(item.contribution_ids),
        item.calculation_status.value,
        item.applicability_status.value,
        item.evidence_status.value,
        numeric_cell(trade.mass_kg if trade else None),
        numeric_cell(trade.delay_s if trade else None),
        numeric_cell(trade.attenuation_db if trade else None),
        trade.attenuation_basis if trade and trade.attenuation_basis else "",
        numeric_cell(trade.input_power_w if trade else None),
        numeric_cell(trade.output_power_w if trade else None),
        numeric_cell(trade.lost_power_w if trade else None),
        joined_cell(item.diagnostic_codes),
    )


__all__ = ["run_csv_files"]
