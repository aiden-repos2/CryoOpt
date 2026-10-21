"""Write operating cases and cost differences to CSV."""

from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.io.csv_encoding import CsvFile, encode_csv, joined_cell, numeric_cell


def study_diff_csv_files(
    diff: ScenarioDiffV2,
) -> tuple[CsvFile, CsvFile]:
    case_columns = (
        "comparison_id",
        "scenario_id",
        "is_baseline",
        "case_status",
        "case_id",
        "kind",
        "workload_id",
        "required_for_design",
        "installation_id",
        "operating_configuration_id",
        "operating_state_id",
        "same_configuration",
        "required_channels",
        "required_stage_ids",
        "required_study_constraints",
        "channel_requirements_met",
        "thermal_limits_met",
        "study_constraints_met",
        "requirements_met",
        "smallest_stage_margin_w",
        "smallest_margin_delta_w",
    )
    case_rows: list[tuple[str, ...]] = []
    for case_item in diff.operating_cases:
        case = case_item.case
        case_result = case_item.result
        case_rows.append(
            (
                diff.diff_id,
                case_item.scenario_id,
                str(case_item.scenario_id == diff.baseline_scenario_id).lower(),
                case_item.status,
                case.case_id if case else "",
                case.kind if case else "",
                case.workload_id if case else "",
                _boolean(case.required_for_design) if case else "",
                case_item.installation_id or "",
                case_item.operating_configuration_id or "",
                case_item.operating_state_id or "",
                _boolean(case_item.same_configuration),
                joined_cell(
                    tuple(
                        f"{part.channel_kind}:{part.count}"
                        for part in case.required_channels
                    )
                )
                if case
                else "",
                joined_cell(case.required_stage_ids) if case else "",
                joined_cell(case.required_study_constraints) if case else "",
                _boolean(case_result.channel_requirements_met) if case_result else "",
                _boolean(case_result.thermal_limits_met) if case_result else "",
                joined_cell(
                    tuple(
                        f"{key}:{_boolean(value) if value is not None else 'unknown'}"
                        for key, value in sorted(
                            case_result.study_constraints_met.items()
                        )
                    )
                )
                if case_result
                else "",
                _boolean(case_result.overall_requirements_met) if case_result else "",
                numeric_cell(case_result.smallest_stage_margin_w)
                if case_result
                else "",
                numeric_cell(case_item.smallest_margin_delta_w),
            )
        )
    cost_columns = (
        "comparison_id",
        "scenario_id",
        "is_baseline",
        "cost_status",
        "outcome_state",
        "currency",
        "price_year",
        "horizon_years",
        "capital_total",
        "capital_status",
        "capital_delta",
        "annual_electricity",
        "annual_maintenance",
        "annual_helium",
        "annual_operating_total",
        "ownership_total",
        "ownership_delta",
        "missing_categories",
    )
    cost_rows: list[tuple[str, ...]] = []
    for cost_item in diff.costs:
        cost_result = cost_item.result
        cost_rows.append(
            (
                diff.diff_id,
                cost_item.scenario_id,
                str(cost_item.scenario_id == diff.baseline_scenario_id).lower(),
                cost_item.status,
                cost_result.outcome.state if cost_result else "",
                cost_result.currency if cost_result else "",
                str(cost_result.price_year) if cost_result else "",
                numeric_cell(cost_result.horizon_years) if cost_result else "",
                numeric_cell(cost_result.capital_total) if cost_result else "",
                cost_item.capital_status or "",
                numeric_cell(cost_item.capital_delta),
                numeric_cell(cost_result.annual_electricity) if cost_result else "",
                numeric_cell(cost_result.annual_maintenance) if cost_result else "",
                numeric_cell(cost_result.annual_helium) if cost_result else "",
                numeric_cell(cost_result.annual_operating_total) if cost_result else "",
                numeric_cell(cost_result.ownership_total) if cost_result else "",
                numeric_cell(cost_item.ownership_delta),
                joined_cell(cost_result.missing_categories) if cost_result else "",
            )
        )
    return (
        CsvFile(
            "comparison_operating_cases.csv", encode_csv(case_columns, tuple(case_rows))
        ),
        CsvFile("comparison_costs.csv", encode_csv(cost_columns, tuple(cost_rows))),
    )


def _boolean(value: bool | None) -> str:
    return "" if value is None else str(value).lower()
