"""Summarize requirements and costs across scenarios."""

from dataclasses import replace

from cryoopt.contracts.diff import RunOutcomeReference, ScenarioDiff
from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.visualization.summary_tables import SummaryField, summary_table
from cryoopt.visualization.view_cells import ViewSource, source_statuses, view_source
from cryoopt.visualization.view_types import ViewSpec


def diff_summary_views(
    diff: ScenarioDiff,
) -> tuple[ViewSpec, ...]:
    source = view_source(diff)
    views = []
    if isinstance(diff, ScenarioDiffV2):
        views.append(_checks(diff, source))
    rows = tuple(
        (
            ("scenario_id", "Scenario", None),
            ("outcome_type", "Outcome", None),
            (
                "status/calculation_status"
                if isinstance(item, RunOutcomeReference)
                else "status",
                "Calculation",
                None,
            ),
            (
                "status/feasibility_status"
                if isinstance(item, RunOutcomeReference)
                else "status",
                "Capacity status",
                None,
            ),
        )
        for item in diff.scenario_outcomes
    )
    overview = summary_table(
        diff,
        source,
        "diff",
        "Scenario summary",
        (
            ("scenario_id", "Scenario", None),
            ("outcome_type", "Outcome", None),
            ("calculation", "Calculation", None),
            ("capacity", "Capacity status", None),
        ),
        tuple(f"/scenario_outcomes/{index}" for index in range(len(rows))),
        row_fields=rows,
        notices=(f"Explicit baseline: {diff.baseline_scenario_id}",),
    )
    views.append(
        replace(overview, statuses=source_statuses(source, "", ("comparison_status",)))
    )
    if isinstance(diff, ScenarioDiffV2):
        views.extend(_costs(diff, source))
    return tuple(views)


def _checks(
    diff: ScenarioDiffV2,
    source: ViewSource,
) -> ViewSpec:
    results = tuple(
        item.result for item in diff.operating_cases if item.result is not None
    )
    checks = (
        tuple(
            sorted(
                set.intersection(*(set(item.study_constraints_met) for item in results))
            )
        )
        if results
        else ()
    )
    fields: tuple[SummaryField, ...] = (
        ("scenario_id", "Scenario", None),
        ("status", "Comparability", None),
        ("result/overall_requirements_met", "All requirements met", None),
        ("result/channel_requirements_met", "Channels met", None),
        ("result/thermal_limits_met", "Stage capacities met", None),
        *(
            (
                "result/study_constraints_met/" + key,
                key.replace("_", " ") + " met",
                None,
            )
            for key in checks
        ),
    )
    return summary_table(
        diff,
        source,
        "diff-requirements",
        "Requirements by scenario",
        fields,
        tuple(
            f"/operating_cases/{index}" for index in range(len(diff.operating_cases))
        ),
        notices=(
            "Requirements and comparability are separate. Unavailable is not a pass.",
            "Only shared checks appear as columns. Individual case details "
            "retain other checks.",
        ),
    )


def _costs(
    diff: ScenarioDiffV2,
    source: ViewSource,
) -> tuple[ViewSpec, ...]:
    capital: tuple[SummaryField, ...] = (
        ("scenario_id", "Scenario", None),
        ("result/currency", "Currency", None),
        ("result/price_year", "Price year", None),
        ("result/capital_total", "Capital total", "money"),
        ("capital_status", "Capital comparability", None),
        ("capital_delta", "Capital difference", "money"),
    )
    ownership: tuple[SummaryField, ...] = (
        ("scenario_id", "Scenario", None),
        ("result/annual_operating_total", "Annual operating total", "money"),
        ("result/ownership_total", "Ownership total", "money"),
        ("status", "Ownership comparability", None),
        ("ownership_delta", "Ownership difference", "money"),
    )
    bases = tuple(f"/costs/{index}" for index in range(len(diff.costs)))
    currencies = tuple(
        item.result.currency if item.result is not None else None for item in diff.costs
    )
    return tuple(
        summary_table(
            diff,
            source,
            "diff-" + name,
            title,
            fields,
            bases,
            currencies=currencies,
            notices=(
                "Capital prices do not establish equal capability. "
                "Missing annual costs do not equal zero.",
            ),
        )
        for name, title, fields in (
            ("capital", "Purchase prices", capital),
            ("ownership", "Operating and ownership costs", ownership),
        )
    )
