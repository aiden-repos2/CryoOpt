"""Temperature display conversion without changing source values or identities."""

from dataclasses import replace

from cryoopt.units import to_si
from cryoopt.visualization.view_cells import format_value
from cryoopt.visualization.view_types import DisplayCell, ViewSpec


def temperature_display(view: ViewSpec, unit: str) -> ViewSpec:
    if unit not in {"K", "mK"}:
        raise ValueError("Temperature display supports K or mK.")
    columns = tuple(
        replace(
            column,
            label=column.label.replace("(K)", f"({unit})").replace("(mK)", f"({unit})"),
        )
        for column in view.columns
    )
    rows = tuple(
        replace(row, cells=tuple(_cell(cell, unit) for cell in row.cells))
        for row in view.rows
    )
    return replace(view, columns=columns, rows=rows)


def _cell(cell: DisplayCell, unit: str) -> DisplayCell:
    if cell.display_unit not in {"K", "mK"} or cell.display_unit == unit:
        return cell
    value = cell.raw_value
    if value is not None:
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or cell.unit is None
        ):
            raise ValueError("Temperature display requires a numeric source and unit.")
        value = to_si(float(value), cell.unit, unit)
    return replace(
        cell,
        display_value=value,
        display_unit=unit,
        display_text=format_value(value, unit, missing_text=cell.display_text),
    )
