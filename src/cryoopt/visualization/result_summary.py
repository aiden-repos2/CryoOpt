"""Decision-first run summaries copied from saved calculation fields."""

from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.visualization.diff_summary import diff_summary_views
from cryoopt.visualization.summary_tables import SummaryField, summary_table
from cryoopt.visualization.view_cells import RUN_STATUS_FIELDS, view_source
from cryoopt.visualization.view_types import ViewSpec

_STAGES: tuple[SummaryField, ...] = (
    ("stage_id", "Stage", None),
    ("capacity_basis", "Capacity basis", None),
    ("capacity_required_w", "Load (W)", "W"),
    ("capacity_w", "Capacity (W)", "W"),
    ("margin_w", "Margin (W)", "W"),
    ("reserve_fraction", "Reserve (fraction)", "1"),
    ("reserve_threshold", "Target (fraction)", "1"),
    ("reserve_status", "Reserve status", None),
    ("feasibility_status", "Capacity status", None),
)
_CHECKS: tuple[SummaryField, ...] = (
    ("overall_requirements_met", "All requirements met", None),
    ("required_for_decision", "Required for decision", None),
    ("channel_requirements_met", "Channels met", None),
    ("thermal_limits_met", "Stage capacities met", None),
)
_COSTS: tuple[SummaryField, ...] = (
    ("currency", "Currency", None),
    ("price_year", "Price year", None),
    ("capital_total", "Capital total", "money"),
    ("annual_operating_total", "Annual operating total", "money"),
    ("ownership_total", "Ownership total", "money"),
    ("outcome/state", "Cost completeness", None),
)


def run_summary_views(run: AnalysisRun) -> tuple[ViewSpec, ...]:
    source = view_source(run)
    title = f"Results summary - {run.input.scenario_id}"
    views = []
    case = run.study_results.operating_case if isinstance(run, AnalysisRunV2) else None
    if case is not None:
        fields = (
            *_CHECKS,
            *(
                (f"study_constraints_met/{key}", key.replace("_", " ") + " met", None)
                for key in case.study_constraints_met
            ),
        )
        views.append(
            summary_table(
                run,
                source,
                "requirements",
                title,
                fields,
                ("/study_results/operating_case",),
                notices=(
                    "Only declared requirements are checked. "
                    "Unavailable is not a pass.",
                ),
            )
        )
    views.append(
        summary_table(
            run,
            source,
            "status",
            title if case is None else "Recorded calculation status",
            tuple((name, name.replace("_", " "), None) for name in RUN_STATUS_FIELDS),
            ("/status",),
        )
    )
    views.append(
        summary_table(
            run,
            source,
            "stages",
            f"Stage summary - {run.input.scenario_id}",
            _STAGES,
            tuple(
                f"/stage_balances/{index}" for index in range(len(run.stage_balances))
            ),
            notices=(
                "Load uses the recorded total or incremental capacity basis. "
                "Missing is not zero.",
                "Reserve targets affect requirements only when reserve "
                "is explicitly required.",
            ),
        )
    )
    cost = run.study_results.cost if isinstance(run, AnalysisRunV2) else None
    if cost is not None:
        views.append(
            summary_table(
                run,
                source,
                "cost",
                f"Known cost totals - {run.input.scenario_id}",
                _COSTS,
                ("/study_results/cost",),
                currencies=(cost.currency,),
                notices=(
                    "Known capital costs remain visible when annual "
                    "or ownership totals are unavailable.",
                ),
            )
        )
    return tuple(views)


__all__ = ["diff_summary_views", "run_summary_views"]
