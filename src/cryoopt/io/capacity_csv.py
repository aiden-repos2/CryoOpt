"""Read explicitly unit-labeled cooling-capacity points from a spreadsheet CSV."""

import csv
import io
from collections.abc import Iterator
from math import isfinite
from pathlib import Path

from cryoopt.contracts.capacity import CapacityKnot, TabulatedCapacity
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.validation_limits import MAX_CURVE_POINTS, MAX_PROJECT_BYTES

_TEMPERATURE_COLUMNS = {"temperature_K": "K", "temperature_mK": "mK"}
_POWER_COLUMNS = {
    f"{name}_{suffix}": unit
    for name in ("capacity", "cooling_power")
    for suffix, unit in (
        ("W", "W"),
        ("mW", "mW"),
        ("uW", "uW"),
        ("µW", "uW"),
        ("μW", "uW"),
    )
}
CAPACITY_CSV_COLUMNS = (
    "Use two columns with units in their headers, for example "
    "temperature_mK,capacity_uW. Temperature can use K or mK. "
    "Capacity (or cooling_power) can use W, mW, or uW."
)


def read_capacity_csv(path: Path) -> TabulatedCapacity:
    """Load an entire valid curve, preserving the units supplied in the headers."""
    with path.open("rb") as source:
        data = source.read(MAX_PROJECT_BYTES + 1)
    if len(data) > MAX_PROJECT_BYTES:
        raise ValueError("The CSV is larger than 10 MiB.")
    try:
        source_text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Save the file as a UTF-8 CSV and try again.") from exc
    return _read_curve(_csv_rows(source_text))


def _csv_rows(text: str) -> Iterator[tuple[int, list[str]]]:
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        for row in reader:
            yield reader.line_num, row
    except csv.Error as exc:
        raise ValueError(f"Line {reader.line_num}: invalid CSV ({exc}).") from exc


def _read_curve(rows: Iterator[tuple[int, list[str]]]) -> TabulatedCapacity:
    _, columns = next(rows, (1, []))
    header = [value.strip() for value in columns]
    temperature_column = next(
        (index for index, name in enumerate(header) if name in _TEMPERATURE_COLUMNS),
        None,
    )
    if (
        len(header) != 2
        or temperature_column is None
        or header[1 - temperature_column] not in _POWER_COLUMNS
    ):
        raise ValueError(CAPACITY_CSV_COLUMNS)
    power_column = 1 - temperature_column
    temperature_unit = _TEMPERATURE_COLUMNS[header[temperature_column]]
    power_unit = _POWER_COLUMNS[header[power_column]]
    knots: list[CapacityKnot] = []
    last_temperature = 0.0
    for line, row in rows:
        if not row or (len(row) == 1 and not row[0].strip()):
            continue
        if len(row) != 2:
            raise ValueError(f"Line {line}: expected two columns.")
        if len(knots) == MAX_CURVE_POINTS:
            raise ValueError(
                f"Line {line}: the curve can have up to {MAX_CURVE_POINTS:,} points."
            )
        temperature = _number(row[temperature_column], line, "temperature")
        power = _number(row[power_column], line, "cooling power")
        if temperature <= 0:
            raise ValueError(f"Line {line}: the temperature must be above zero.")
        if temperature <= last_temperature:
            raise ValueError(f"Line {line}: temperatures must increase with each row.")
        if power < 0:
            raise ValueError(f"Line {line}: cooling power cannot be negative.")
        knots.append(
            CapacityKnot(
                temperature=QuantityValue(value=temperature, unit=temperature_unit),
                capacity=QuantityValue(value=power, unit=power_unit),
            )
        )
        last_temperature = temperature
    if len(knots) < 2:
        raise ValueError("A cooling curve needs at least two data rows.")
    return TabulatedCapacity(knots=tuple(knots))


def _number(cell: str, line: int, label: str) -> float:
    try:
        number = float(cell)
    except ValueError:
        number = float("nan")
    if not isfinite(number):
        raise ValueError(f"Line {line}: enter a finite number for {label}.")
    return number
