"""Bounded, line-numbered UTF-8 tables shared by the measurement importers."""

import csv
import io
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Any

from cryoopt.validation_limits import MAX_PROJECT_BYTES


@dataclass(frozen=True, slots=True)
class ImportPreview:
    draft: dict[str, Any]
    scenario_id: str
    summary: str


def read_rows(
    path: Path, required: set[str], optional: set[str] | None = None
) -> list[tuple[int, dict[str, str]]]:
    with path.open("rb") as stream:
        data = stream.read(MAX_PROJECT_BYTES + 1)
    if len(data) > MAX_PROJECT_BYTES:
        raise ValueError(f"{path.name} exceeds 10 MiB.")
    try:
        source = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Save {path.name} as a UTF-8 CSV.") from exc
    reader = csv.reader(io.StringIO(source, newline=""), strict=True)
    try:
        header = [key.strip() for key in next(reader, [])]
        names = set(header)
        if not header or "" in names or len(names) != len(header):
            raise ValueError("Line 1: each column needs a unique, nonempty name.")
        missing = sorted(required - names)
        unknown = sorted(names - required - (optional or set()))
        if missing:
            raise ValueError(f"Line 1: missing columns {', '.join(missing)}.")
        if unknown:
            raise ValueError(f"Line 1: unknown columns {', '.join(unknown)}.")
        rows: list[tuple[int, dict[str, str]]] = []
        for row in reader:
            if not row or (len(row) == 1 and not row[0].strip()):
                continue
            if len(row) != len(header):
                raise ValueError(
                    f"Line {reader.line_num}: expected {len(header)} fields "
                    f"({', '.join(header)}), got {len(row)}."
                )
            if len(rows) >= 100_000:
                raise ValueError(f"Line {reader.line_num}: too many rows.")
            fields = dict(zip(header, (cell.strip() for cell in row), strict=True))
            rows.append((reader.line_num, fields))
    except csv.Error as exc:
        raise ValueError(f"Line {reader.line_num}: malformed CSV ({exc}).") from exc
    if not rows:
        raise ValueError("Line 2: supply at least one data row.")
    return rows


def number(value: str, line: int, field: str) -> float:
    try:
        result = float(value)
    except ValueError:
        result = float("nan")
    if not isfinite(result):
        raise ValueError(f"Line {line}, {field}: enter a finite number.")
    return result


def scenario(draft: dict[str, Any], scenario_id: str) -> dict[str, Any]:
    entries = draft.get("scenarios")
    if not isinstance(entries, list) or not scenario_id:
        raise ValueError("Choose a scenario with a stage or add a scenario ID first.")
    matches = [
        entry
        for entry in entries
        if isinstance(entry, dict) and entry.get("scenario_id") == scenario_id
    ]
    if len(matches) != 1:
        raise ValueError(f"Expected one scenario with ID '{scenario_id}'.")
    return matches[0]
