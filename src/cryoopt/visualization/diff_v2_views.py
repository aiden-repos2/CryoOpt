"""Build tables of operating cases and costs by scenario."""

from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.visualization.view_cells import (
    ViewSource,
    source_cell,
    source_statuses,
)
from cryoopt.visualization.view_types import TableColumn, ViewRow, ViewSpec


def study_diff_views(
    diff: ScenarioDiffV2, source: ViewSource
) -> tuple[ViewSpec, ViewSpec]:
    case_columns = (
        ("scenario_id", "Scenario"),
        ("status", "Comparability"),
        ("workload_id", "Workload"),
        ("required_for_design", "Required for design"),
        ("same_configuration", "Same configuration"),
        ("requirements_met", "Requirements met"),
        ("smallest_stage_margin_w", "Smallest stage margin (W)"),
        ("smallest_margin_delta_w", "Margin difference (W)"),
    )
    case_rows = []
    for index, case_item in enumerate(diff.operating_cases):
        base = f"/operating_cases/{index}"
        tags = source_statuses(source, base, ("status",))
        case_paths = (
            f"{base}/scenario_id",
            f"{base}/status",
            f"{base}/case/workload_id" if case_item.case else f"{base}/case",
            f"{base}/case/required_for_design" if case_item.case else f"{base}/case",
            f"{base}/same_configuration",
            f"{base}/result/overall_requirements_met"
            if case_item.result
            else f"{base}/result",
            f"{base}/result/smallest_stage_margin_w"
            if case_item.result
            else f"{base}/result",
            f"{base}/smallest_margin_delta_w",
        )
        case_rows.append(
            ViewRow(
                case_item.scenario_id,
                tuple(
                    source_cell(
                        source,
                        f"case:{case_item.scenario_id}:{name}",
                        path,
                        unit="W"
                        if name
                        in {"smallest_stage_margin_w", "smallest_margin_delta_w"}
                        else None,
                        statuses=tags,
                    )
                    for (name, _), path in zip(case_columns, case_paths, strict=True)
                ),
            )
        )
    cost_columns = (
        ("scenario_id", "Scenario"),
        ("status", "Ownership comparability"),
        ("currency", "Currency"),
        ("price_year", "Price year"),
        ("horizon_years", "Horizon (years)"),
        ("capital_total", "Capital total"),
        ("capital_status", "Capital-price comparability"),
        ("capital_delta", "Supplied capital-price difference"),
        ("annual_operating_total", "Annual operating total"),
        ("ownership_total", "Ownership total"),
        ("ownership_delta", "Ownership difference"),
    )
    cost_rows = []
    for index, cost_item in enumerate(diff.costs):
        base = f"/costs/{index}"
        tags = source_statuses(source, base, ("status",))
        capital_tags = (
            source_statuses(source, base, ("capital_status",))
            if cost_item.capital_status is not None
            else ()
        )
        cost_paths = (
            f"{base}/scenario_id",
            f"{base}/status",
            f"{base}/result/currency" if cost_item.result else f"{base}/result",
            f"{base}/result/price_year" if cost_item.result else f"{base}/result",
            f"{base}/result/horizon_years" if cost_item.result else f"{base}/result",
            f"{base}/result/capital_total" if cost_item.result else f"{base}/result",
            f"{base}/capital_status",
            f"{base}/capital_delta",
            f"{base}/result/annual_operating_total"
            if cost_item.result
            else f"{base}/result",
            f"{base}/result/ownership_total" if cost_item.result else f"{base}/result",
            f"{base}/ownership_delta",
        )
        cost_rows.append(
            ViewRow(
                cost_item.scenario_id,
                tuple(
                    source_cell(
                        source,
                        f"cost:{cost_item.scenario_id}:{name}",
                        path,
                        unit=cost_item.result.currency
                        if cost_item.result
                        and name
                        in {
                            "capital_total",
                            "capital_delta",
                            "annual_operating_total",
                            "ownership_total",
                            "ownership_delta",
                        }
                        else None,
                        statuses=capital_tags
                        if name in {"capital_total", "capital_status", "capital_delta"}
                        else tags,
                        missing_text="Not recorded"
                        if name == "capital_status"
                        else "Unavailable",
                    )
                    for (name, _), path in zip(cost_columns, cost_paths, strict=True)
                ),
            )
        )
    shared = (
        diff.checksum,
        diff.diff_fingerprint,
    )
    return (
        ViewSpec(
            "diff-operating-cases",
            "table",
            "Operating cases",
            *shared,
            tuple(TableColumn(*column) for column in case_columns),
            tuple(case_rows),
            source_statuses(source, "", ("comparison_status",)),
            ("A difference is available only when the saved status is comparable.",),
        ),
        ViewSpec(
            "diff-costs",
            "table",
            "Costs by scenario",
            *shared,
            tuple(TableColumn(*column) for column in cost_columns),
            tuple(cost_rows),
            source_statuses(source, "", ("comparison_status",)),
            (
                "Amounts use each scenario's recorded currency; "
                "unavailable differences are not zero.",
                "Capital differences compare supplied line-item totals in the same "
                "currency and price year, not equivalent capability. Ownership "
                "scenario diffs also require complete annual costs, matching horizon "
                "and operating requirements.",
            ),
        ),
    )


__all__ = ["study_diff_views"]
