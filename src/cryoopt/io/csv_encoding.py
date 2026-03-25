"""Deterministic RFC 4180-style CSV byte encoding."""

import csv
import io
import json
from dataclasses import dataclass

from cryoopt.contracts.base import FrozenContract


@dataclass(frozen=True, slots=True)
class CsvFile:
    name: str
    data: bytes


def encode_csv(
    columns: tuple[str, ...], rows: tuple[tuple[str, ...], ...]
) -> bytes:
    if not columns or len(columns) != len(set(columns)):
        raise ValueError("CSV columns must be nonempty and unique")
    if any(len(row) != len(columns) for row in rows):
        raise ValueError("CSV rows must match the declared columns")
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def numeric_cell(value: float | int | None) -> str:
    if value is None:
        return ""
    return repr(value)


def joined_cell(values: tuple[str, ...]) -> str:
    return ";".join(values)


def contract_cell(value: FrozenContract | None) -> str:
    if value is None:
        return ""
    payload = value.model_dump(mode="json", exclude_none=True)
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


__all__ = [
    "CsvFile",
    "contract_cell",
    "encode_csv",
    "joined_cell",
    "numeric_cell",
]
