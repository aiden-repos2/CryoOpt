"""Exact source pointers and display-only formatting for presentation cells."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import isfinite
from re import search
from typing import cast

from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport
from cryoopt.immutable import deep_freeze
from cryoopt.json_types import JsonValue
from cryoopt.units import to_si
from cryoopt.visualization.view_types import (
    DisplayCell,
    SourceRef,
    StatusTag,
    ViewScalar,
)


@dataclass(frozen=True, slots=True)
class ViewSource:
    checksum: str
    payload: Mapping[str, JsonValue]


def view_source(
    document: AnalysisRun | ScenarioDiff | ValidationReport,
) -> ViewSource:
    payload = document.model_dump(mode="json", exclude_none=False)
    return ViewSource(
        document.checksum, cast(Mapping[str, JsonValue], deep_freeze(payload))
    )


def pointer_value(payload: Mapping[str, JsonValue], pointer: str) -> JsonValue:
    """Resolve RFC6901 against the complete contract JSON, including null fields."""
    if not pointer.startswith("/"):
        raise ValueError("a cell source pointer must begin with /")
    value: object = payload
    for token in pointer[1:].split("/"):
        if search(r"~(?:[^01]|$)", token):
            raise ValueError("source pointer has an invalid RFC6901 escape")
        name = token.replace("~1", "/").replace("~0", "~")
        if isinstance(value, Mapping):
            value = value[name]
        elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            if not name.isdigit() or (name != "0" and name.startswith("0")):
                raise ValueError("source array indexes must be canonical integers")
            value = value[int(name)]
        else:
            raise ValueError(f"source pointer does not resolve: {pointer}")
    return cast(JsonValue, value)


def source_cell(
    source: ViewSource,
    cell_id: str,
    path: str,
    *,
    unit: str | None = None,
    display_unit: str | None = None,
    statuses: tuple[StatusTag, ...] = (),
    diagnostic_codes: tuple[str, ...] = (),
    missing_text: str = "Unavailable",
) -> DisplayCell:
    raw = pointer_value(source.payload, path)
    if raw is not None and not isinstance(raw, (str, int, float, bool)):
        raise ValueError("display cells require scalar source values")
    value: ViewScalar = raw
    shown_unit = display_unit or unit
    if display_unit is not None and display_unit != unit and value is not None:
        if (
            unit is None
            or isinstance(value, bool)
            or not isinstance(value, (int, float))
        ):
            raise ValueError("unit conversion requires a numeric source and unit")
        value = to_si(float(value), unit, display_unit)
    return DisplayCell(
        cell_id,
        SourceRef(source.checksum, path),
        raw,
        unit,
        value,
        shown_unit,
        format_value(value, shown_unit, missing_text=missing_text),
        statuses,
        diagnostic_codes,
    )


def format_value(
    value: ViewScalar,
    unit: str | None = None,
    *,
    missing_text: str = "Unavailable",
) -> str:
    if value is None:
        return missing_text
    if isinstance(value, float):
        if not isfinite(value):
            raise ValueError("presentation values must be finite")
        text = format(value, ".8g")
    elif isinstance(value, bool):
        text = "Yes" if value else "No"
    else:
        text = str(value)
    return f"{text} {unit}" if unit and unit != "1" else text


def source_statuses(
    source: ViewSource,
    base: str,
    fields: tuple[str, ...],
) -> tuple[StatusTag, ...]:
    return tuple(
        StatusTag(
            name,
            str(pointer_value(source.payload, f"{base}/{name}")),
            SourceRef(source.checksum, f"{base}/{name}"),
        )
        for name in fields
    )


RUN_STATUS_FIELDS = (
    "calculation_status",
    "applicability_status",
    "evidence_status",
    "feasibility_status",
)

__all__ = [
    "RUN_STATUS_FIELDS",
    "ViewSource",
    "format_value",
    "pointer_value",
    "source_cell",
    "source_statuses",
    "view_source",
]
