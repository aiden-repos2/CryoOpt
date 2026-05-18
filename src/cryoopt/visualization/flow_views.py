"""Boundary-inclusive directed contribution views without balance reconstruction."""

from cryoopt.contracts.run import AnalysisRun
from cryoopt.visualization.view_cells import (
    RUN_STATUS_FIELDS,
    ViewSource,
    source_cell,
    source_statuses,
)
from cryoopt.visualization.view_types import TableColumn, ViewRow, ViewSpec


def flow_view(run: AnalysisRun, source: ViewSource) -> ViewSpec:
    columns = (
        ("contribution", "Contribution"),
        ("owner", "Owner"),
        ("model", "Model"),
        ("source", "Heat from"),
        ("target", "Heat to"),
        ("heat_current_w", "Heat current (W)"),
        ("status", "Calculation"),
        ("applicability_status", "Applicability"),
        ("evidence_status", "Evidence"),
    )
    rows = []
    for index, contribution in enumerate(run.contributions):
        base = f"/contributions/{index}"
        paths = (
            "contribution_id",
            "owner_id",
            "model_id",
            "endpoint_node_ids/0" if contribution.endpoint_node_ids else "owner_id",
            "endpoint_node_ids/1"
            if contribution.endpoint_node_ids
            else "receiving_stage_id",
            "heat_current_w",
            "status",
            "applicability_status",
            "evidence_status",
        )
        tags = source_statuses(
            source, base, ("status", "applicability_status", "evidence_status")
        )
        rows.append(
            ViewRow(
                contribution.contribution_id,
                tuple(
                    source_cell(
                        source,
                        f"flow:{contribution.contribution_id}:{column}",
                        f"{base}/{path}",
                        unit="W" if column == "heat_current_w" else None,
                        statuses=tags,
                        diagnostic_codes=contribution.diagnostic_codes,
                    )
                    for (column, _), path in zip(columns, paths, strict=True)
                ),
            )
        )
    return ViewSpec(
        "heat-flow",
        "heat_flow",
        "Directed heat contributions",
        run.checksum,
        run.result_fingerprint,
        tuple(TableColumn(*column) for column in columns),
        tuple(rows),
        source_statuses(source, "/status", RUN_STATUS_FIELDS),
        (
            "Modeled contributions only; no artificial refrigeration-removal links.",
            "Direct-load owners are source nodes. "
            "Zero and unavailable links remain in the table.",
        ),
    )
