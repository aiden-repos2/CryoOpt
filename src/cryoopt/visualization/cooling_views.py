"""Authored cooling data and saved operating points, never evaluated curves."""

from dataclasses import replace

from cryoopt.contracts.capacity import ConstantCapacity, InlineCapacityRecord
from cryoopt.contracts.run import AnalysisRun
from cryoopt.visualization.view_cells import (
    RUN_STATUS_FIELDS,
    ViewSource,
    source_cell,
    source_statuses,
)
from cryoopt.visualization.view_types import (
    DisplayCell,
    StatusTag,
    TableColumn,
    ViewRow,
    ViewSpec,
)


def cooling_views(run: AnalysisRun, source: ViewSource) -> tuple[ViewSpec, ...]:
    stages = {stage.stage_id: index for index, stage in enumerate(run.stage_balances)}
    views = []
    for node_index, node in enumerate(
        run.input.calculation_scenario_snapshot.system.nodes
    ):
        if node.node_id not in stages:
            continue
        base = f"/input/calculation_scenario_snapshot/system/nodes/{node_index}"
        stage_base = f"/stage_balances/{stages[node.node_id]}"
        tags = source_statuses(source, stage_base, RUN_STATUS_FIELDS)
        rows: list[ViewRow] = []
        capacity = node.capacity
        record = capacity.record if capacity is not None else None
        record_base = f"{base}/capacity/record"
        model_base = f"{record_base}/capacity_model"
        if isinstance(record, InlineCapacityRecord):
            model = record.capacity_model
            if isinstance(model, ConstantCapacity):
                for endpoint in ("minimum", "maximum"):
                    rows.append(
                        _point_row(
                            source,
                            node.node_id,
                            f"domain-{endpoint}",
                            base,
                            f"{model_base}/temperature_domain/{endpoint}",
                            f"{model_base}/capacity",
                            record_base,
                            tags,
                        )
                    )
            else:
                for index, _ in enumerate(model.knots):
                    rows.append(
                        _point_row(
                            source,
                            node.node_id,
                            f"knot-{index + 1}",
                            base,
                            f"{model_base}/knots/{index}/temperature",
                            f"{model_base}/knots/{index}/capacity",
                            record_base,
                            tags,
                        )
                    )
        point = source_cell(
            source, f"cooling:{node.node_id}:operating:point", f"{base}/node_id"
        )
        rows.append(
            ViewRow(
                f"{node.node_id}:operating",
                (
                    replace(
                        point,
                        display_text=f"Recorded operating point · {point.display_text}",
                    ),
                    _quantity_cell(
                        source,
                        f"cooling:{node.node_id}:operating:temperature",
                        f"{base}/temperature",
                        "K",
                        tags,
                    ),
                    source_cell(
                        source,
                        f"cooling:{node.node_id}:operating:capacity",
                        f"{stage_base}/capacity_w",
                        unit="W",
                        statuses=tags,
                        diagnostic_codes=run.stage_balances[
                            stages[node.node_id]
                        ].diagnostic_codes,
                    ),
                    source_cell(
                        source,
                        f"cooling:{node.node_id}:operating:record",
                        f"{record_base}/record_id"
                        if record is not None
                        else f"{base}/capacity",
                        statuses=tags,
                    ),
                    source_cell(
                        source,
                        f"cooling:{node.node_id}:operating:basis",
                        f"{stage_base}/capacity_basis",
                        statuses=tags,
                    ),
                ),
            )
        )
        conditions = (
            tuple(
                (field, index)
                for field in ("source_conditions", "held_constant_conditions")
                for index in range(len(getattr(record, field)))
            )
            if isinstance(record, InlineCapacityRecord)
            else ()
        )
        if conditions:
            rows = [
                replace(
                    row,
                    cells=(
                        *row.cells,
                        *(
                            source_cell(
                                source,
                                f"cooling:{row.row_id}:{field}:{index}",
                                f"{record_base}/{field}/{index}",
                                statuses=tags,
                            )
                            for field, index in conditions
                        ),
                    ),
                )
                for row in rows
            ]
        notices = (
            "Authored knots are markers, not an evaluated PCHIP curve; "
            "no extrapolation is drawn.",
            "A constant record is shown only across its declared temperature domain.",
            "The operating capacity is copied from the saved stage result, "
            "not recomputed.",
        )
        views.append(
            ViewSpec(
                f"cooling:{node.node_id}",
                "cooling_curve",
                f"Cooling data · {node.node_id}",
                run.checksum,
                run.result_fingerprint,
                tuple(
                    TableColumn(*item)
                    for item in (
                        ("point", "Source point"),
                        ("temperature", "Temperature (K)"),
                        ("capacity", "Capacity (W)"),
                        ("record", "Capacity record"),
                        ("capacity_basis", "Capacity basis"),
                    )
                )
                + tuple(
                    TableColumn(
                        f"{field}_{index}", f"{field.replace('_', ' ')} {index + 1}"
                    )
                    for field, index in conditions
                ),
                tuple(rows),
                tags,
                notices,
            )
        )
    return tuple(views)


def _quantity_cell(
    source: ViewSource,
    cell_id: str,
    path: str,
    unit: str,
    tags: tuple[StatusTag, ...],
) -> DisplayCell:
    from cryoopt.visualization.view_cells import pointer_value

    authored_unit = str(pointer_value(source.payload, f"{path}/unit"))
    return source_cell(
        source,
        cell_id,
        f"{path}/value",
        unit=authored_unit,
        display_unit=unit,
        statuses=tags,
    )


def _point_row(
    source: ViewSource,
    node_id: str,
    role: str,
    node_base: str,
    temperature_path: str,
    capacity_path: str,
    record_base: str,
    tags: tuple[StatusTag, ...],
) -> ViewRow:
    identity = f"cooling:{node_id}:{role}"
    point = source_cell(source, f"{identity}:point", f"{node_base}/node_id")
    return ViewRow(
        f"{node_id}:{role}",
        (
            replace(point, display_text=f"Authored {role} · {point.display_text}"),
            _quantity_cell(
                source, f"{identity}:temperature", temperature_path, "K", tags
            ),
            _quantity_cell(source, f"{identity}:capacity", capacity_path, "W", tags),
            source_cell(
                source, f"{identity}:record", f"{record_base}/record_id", statuses=tags
            ),
            source_cell(
                source,
                f"{identity}:basis",
                f"{record_base}/capacity_basis",
                statuses=tags,
            ),
        ),
    )
