"""Complete stage ledgers and capacity fields copied from frozen balances."""

from cryoopt.contracts.run import AnalysisRun
from cryoopt.visualization.view_cells import (
    RUN_STATUS_FIELDS,
    ViewSource,
    source_cell,
    source_statuses,
)
from cryoopt.visualization.view_types import TableColumn, ViewRow, ViewSpec

STAGE_FIELDS = (
    ("stage_id", "Stage", None),
    ("known_heat_in_subtotal_w", "Known input subtotal", "W"),
    ("known_heat_out_subtotal_w", "Known output subtotal", "W"),
    ("gross_heat_in_w", "Gross input", "W"),
    ("gross_heat_out_w", "Gross output", "W"),
    ("signed_balance_w", "Signed balance", "W"),
    ("cooling_required_w", "Cooling required", "W"),
    ("heating_required_w", "Heating required", "W"),
    ("capacity_comparison_balance_w", "Load on the selected capacity basis", "W"),
    ("capacity_required_w", "Capacity required", "W"),
    ("capacity_w", "Capacity", "W"),
    ("capacity_basis", "Capacity basis", None),
    ("margin_w", "Margin", "W"),
    ("utilization", "Utilization", "1"),
    ("reserve_fraction", "Reserve fraction", "1"),
    ("reserve_threshold", "Reserve threshold", "1"),
    ("reserve_status", "Reserve status", None),
    ("bottleneck_rank", "Bottleneck rank", None),
    ("calculation_status", "Calculation", None),
    ("applicability_status", "Applicability", None),
    ("evidence_status", "Evidence", None),
    ("feasibility_status", "Feasibility", None),
)


def stage_view(run: AnalysisRun, source: ViewSource) -> ViewSpec:
    rows = []
    for index, stage in enumerate(run.stage_balances):
        base = f"/stage_balances/{index}"
        tags = source_statuses(source, base, (*RUN_STATUS_FIELDS, "reserve_status"))
        rows.append(
            ViewRow(
                stage.stage_id,
                tuple(
                    source_cell(
                        source,
                        f"stage:{stage.stage_id}:{name}",
                        f"{base}/{name}",
                        unit=unit,
                        statuses=tags,
                        diagnostic_codes=stage.diagnostic_codes,
                    )
                    for name, _, unit in STAGE_FIELDS
                ),
            )
        )
    return ViewSpec(
        "stage-budget",
        "stage_budget",
        "Stage heat budget and cooling margins",
        run.checksum,
        run.result_fingerprint,
        tuple(TableColumn(name, label) for name, label, _ in STAGE_FIELDS),
        tuple(rows),
        source_statuses(source, "/status", RUN_STATUS_FIELDS),
        (
            "Known subtotals are not complete totals; "
            "inspect every stage status and capacity basis.",
        ),
    )
