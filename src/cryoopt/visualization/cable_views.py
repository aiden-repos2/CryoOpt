"""Cable ledger entries and optional trade metrics without aggregation."""

from cryoopt.contracts.run import AnalysisRun
from cryoopt.visualization.view_cells import (
    RUN_STATUS_FIELDS,
    ViewSource,
    source_cell,
    source_statuses,
)
from cryoopt.visualization.view_types import TableColumn, ViewRow, ViewSpec

TRADE_FIELDS = (
    ("mass_kg", "Mass", "kg"),
    ("delay_s", "Delay", "s"),
    ("attenuation_db", "Attenuation", "dB"),
    ("attenuation_basis", "Attenuation basis", None),
    ("input_power_w", "Input power", "W"),
    ("output_power_w", "Output power", "W"),
    ("lost_power_w", "Lost power", "W"),
)


def cable_views(run: AnalysisRun, source: ViewSource) -> tuple[ViewSpec, ...]:
    return (_cable_terms(run, source), _cable_trade(run, source))


def _cable_terms(run: AnalysisRun, source: ViewSource) -> ViewSpec:
    columns = (
        ("cable_id", "Cable"),
        ("contribution", "Segment contribution"),
        ("node_id", "Ledger node"),
        ("signed_heat_w", "Signed heat at node (W)"),
        ("heat_current_w", "Segment heat current (W)"),
        ("source", "Heat from"),
        ("target", "Heat to"),
        ("status", "Calculation"),
    )
    located = {
        item.contribution_id: (index, item)
        for index, item in enumerate(run.contributions)
    }
    rows = []
    for cable_index, cable in enumerate(run.cable_results):
        for contribution_id in cable.contribution_ids:
            index, contribution = located[contribution_id]
            base = f"/contributions/{index}"
            tags = source_statuses(
                source, base, ("status", "applicability_status", "evidence_status")
            )
            for entry_index in range(max(1, len(contribution.ledger_entries))):
                ledger = f"{base}/ledger_entries/{entry_index}"
                paths = (
                    f"/cable_results/{cable_index}/cable_id",
                    f"{base}/contribution_id",
                    f"{ledger}/node_id"
                    if contribution.ledger_entries
                    else f"{base}/endpoint_node_ids/1",
                    f"{ledger}/signed_heat_w"
                    if contribution.ledger_entries
                    else f"{base}/heat_current_w",
                    f"{base}/heat_current_w",
                    f"{base}/endpoint_node_ids/0",
                    f"{base}/endpoint_node_ids/1",
                    f"{base}/status",
                )
                node_id = (
                    contribution.ledger_entries[entry_index].node_id
                    if contribution.ledger_entries
                    else "unavailable"
                )
                row_id = f"{cable.cable_id}:{contribution_id}:{node_id}"
                rows.append(
                    ViewRow(
                        row_id,
                        tuple(
                            source_cell(
                                source,
                                f"cable-term:{row_id}:{column}",
                                path,
                                unit="W" if column.endswith("_w") else None,
                                statuses=tags,
                                diagnostic_codes=contribution.diagnostic_codes,
                            )
                            for (column, _), path in zip(columns, paths, strict=True)
                        ),
                    )
                )
    return ViewSpec(
        "cable-contributions",
        "cable_contributions",
        "Cable segments and intercept ledger",
        run.checksum,
        run.result_fingerprint,
        tuple(TableColumn(*column) for column in columns),
        tuple(rows),
        source_statuses(source, "/status", RUN_STATUS_FIELDS),
        (
            "Each signed ledger entry is retained; outbound heat is negative. "
            "Rows are not summed.",
        ),
    )


def _cable_trade(run: AnalysisRun, source: ViewSource) -> ViewSpec:
    rows = []
    for index, cable in enumerate(run.cable_results):
        base = f"/cable_results/{index}"
        tags = source_statuses(
            source,
            base,
            ("calculation_status", "applicability_status", "evidence_status"),
        )
        cells = [
            source_cell(
                source,
                f"cable-trade:{cable.cable_id}:id",
                f"{base}/cable_id",
                statuses=tags,
            )
        ]
        cells.extend(
            source_cell(
                source,
                f"cable-trade:{cable.cable_id}:{field}",
                f"{base}/trade/{field}" if cable.trade is not None else f"{base}/trade",
                unit=unit,
                statuses=tags,
                diagnostic_codes=cable.diagnostic_codes,
            )
            for field, _, unit in TRADE_FIELDS
        )
        rows.append(ViewRow(cable.cable_id, tuple(cells)))
    return ViewSpec(
        "cable-trade",
        "cable_trade",
        "Cable mass and electrical trade attributes",
        run.checksum,
        run.result_fingerprint,
        (
            TableColumn("cable_id", "Cable"),
            *(TableColumn(field, label) for field, label, _ in TRADE_FIELDS),
        ),
        tuple(rows),
        source_statuses(source, "/status", RUN_STATUS_FIELDS),
        (
            "Optional unavailable attributes are not zero. "
            "Attenuation retains its stated reference basis.",
        ),
    )
