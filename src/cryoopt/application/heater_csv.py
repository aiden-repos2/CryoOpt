"""Load heater measurements without treating added power as total cooling power."""

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from cryoopt.contracts.response_datasets import (
    MxcResponseDataset,
    PlateResponseDataset,
    ResponseDataset,
)
from cryoopt.io.measurement_csv import number, read_rows
from cryoopt.validation_limits import MAX_CURVE_POINTS

_METADATA = (
    "dataset_id",
    "stage_id",
    "installation_id",
    "operating_configuration_id",
    "operating_state_id",
    "conditions",
    "zero_reference",
    "source",
)
_TEMPERATURES = {"temperature_K": "K", "temperature_mK": "mK"}
_POWERS = {
    f"{name}_{unit}": unit.replace("µ", "u").replace("μ", "u")
    for name in ("power", "applied_power", "q50", "q4")
    for unit in ("W", "mW", "uW", "µW", "μW", "nW", "pW")
}
_FIELD_NAMES = {
    "source_note": "source",
    "target_stage_id": "stage_id",
    "load_zero_reference": "zero_reference",
    "held_constant_conditions": "conditions",
}


def read_heater_csv(path: Path) -> tuple[int, ResponseDataset]:
    """Read one installation, operating state, load zero and holdout split."""
    rows = read_rows(path, {"role", *_METADATA}, {"point_id", *_TEMPERATURES, *_POWERS})
    first_line, first = rows[0]
    temperature = _temperature_column(first)
    powers = _power_columns(first)
    fields = _metadata(first, first_line)
    points: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line, row in rows:
        if len(points) >= MAX_CURVE_POINTS:
            raise ValueError(
                f"Line {line}, point_id: use at most {MAX_CURVE_POINTS:,} readings."
            )
        for key in _METADATA:
            if row[key] and row[key] != first[key]:
                raise ValueError(
                    f"Line {line}, {key}: keep one value throughout a sweep."
                )
        point_id = row.get("point_id", f"reading-{len(points) + 1}")
        if not point_id or point_id in seen:
            raise ValueError(f"Line {line}, point_id: use a unique reading ID.")
        seen.add(point_id)
        if row["role"] not in ("calibration", "holdout"):
            raise ValueError(f"Line {line}, role: choose calibration or holdout.")
        measured = number(row[temperature], line, temperature)
        if measured <= 0:
            raise ValueError(f"Line {line}, {temperature}: enter a temperature > 0.")
        point: dict[str, Any] = {
            "point_id": point_id,
            "temperature": measured,
            "role": row["role"],
        }
        for key, header in powers.items():
            power = number(row[header], line, header)
            if power < 0:
                raise ValueError(f"Line {line}, {header}: power cannot be negative.")
            point[key] = power
        points.append(point)

    calibration = [p for p in points if p["role"] == "calibration"]
    if len({tuple(p[key] for key in powers) for p in calibration}) < 2:
        raise ValueError(
            f"Line {first_line} onward, role and {', '.join(powers.values())}: "
            "fitting needs at least two distinct calibration loads. "
            "Use an additional holdout reading to check the fit."
        )
    domain: dict[str, float] = {}
    for key, header in powers.items():
        label = "power" if key == "applied_power" else key
        low, high = min(p[key] for p in points), max(p[key] for p in points)
        if low >= high:
            raise ValueError(
                f"Line {first_line} onward, {header}: plate measurements need "
                "a nonzero load span in each power column."
            )
        domain[f"{label}_min"], domain[f"{label}_max"] = low, high
        fields[f"{label}_unit"] = _POWERS[header]
    fields.update(
        temperature_unit=_TEMPERATURES[temperature], points=points, domain=domain
    )
    contract = MxcResponseDataset if len(powers) == 1 else PlateResponseDataset
    try:
        return first_line, contract.model_validate_json(json.dumps(fields), strict=True)
    except ValidationError as exc:
        # The contracts own ID syntax, units and text limits. Point indices
        # in their diagnostic paths need translating back to physical CSV lines.
        error = exc.errors()[0]
        location = error["loc"]
        index = (
            int(location[1]) if len(location) >= 2 and location[0] == "points" else 0
        )
        key = str(location[-1]) if location else "temperature or power"
        label = powers.get(key, _FIELD_NAMES.get(key, key))
        raise ValueError(f"Line {rows[index][0]}, {label}: {error['msg']}.") from exc


def _temperature_column(row: dict[str, str]) -> str:
    columns = row.keys() & _TEMPERATURES.keys()
    if len(columns) != 1:
        raise ValueError("Line 1: supply either temperature_K or temperature_mK.")
    return columns.pop()


def _power_columns(row: dict[str, str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for column in row.keys() & _POWERS.keys():
        name = column.rsplit("_", 1)[0]
        if name == "power":
            name = "applied_power"
        if name in result:
            raise ValueError(f"Line 1, {column}: use only one unit per power column.")
        result[name] = column
    if set(result) not in ({"applied_power"}, {"q50", "q4"}):
        raise ValueError(
            "Line 1: use one power column (e.g. power_uW) for a mixing chamber "
            "or both q50_W and q4_W for a plate. Include a unit in each header."
        )
    return result


def _metadata(row: dict[str, str], line: int) -> dict[str, Any]:
    for key in _METADATA:
        if not row[key]:
            raise ValueError(f"Line {line}, {key}: required on the first reading.")
    conditions = [value.strip() for value in row["conditions"].split("|")]
    if any(not value or len(value) > 1000 for value in conditions):
        raise ValueError(
            f"Line {line}, conditions: use 1-1,000 characters per condition."
        )
    return {
        "dataset_id": row["dataset_id"],
        "dataset_version": "1.0.0",
        "target_stage_id": row["stage_id"],
        "installation_id": row["installation_id"],
        "operating_configuration_id": row["operating_configuration_id"],
        "operating_state_id": row["operating_state_id"],
        "held_constant_conditions": conditions,
        "load_reference": "applied_incremental",
        "load_zero_reference": row["zero_reference"],
        "source_note": row["source"],
    }
