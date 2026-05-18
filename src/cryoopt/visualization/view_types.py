"""Frozen source-mapped data shared by charts, accessible tables, and reports."""

from dataclasses import dataclass
from typing import Literal

type ViewScalar = str | int | float | bool | None
type ViewKind = Literal[
    "heat_flow",
    "stage_budget",
    "cooling_curve",
    "cable_contributions",
    "cable_trade",
    "scenario_comparison",
    "table",
]


@dataclass(frozen=True, slots=True)
class SourceRef:
    checksum: str
    path: str


@dataclass(frozen=True, slots=True)
class StatusTag:
    name: str
    value: str
    source: SourceRef


@dataclass(frozen=True, slots=True)
class DisplayCell:
    cell_id: str
    source: SourceRef
    raw_value: ViewScalar
    unit: str | None
    display_value: ViewScalar
    display_unit: str | None
    display_text: str
    statuses: tuple[StatusTag, ...] = ()
    diagnostic_codes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class TableColumn:
    column_id: str
    label: str


@dataclass(frozen=True, slots=True)
class ViewRow:
    row_id: str
    cells: tuple[DisplayCell, ...]


@dataclass(frozen=True, slots=True)
class ViewSpec:
    view_id: str
    kind: ViewKind
    title: str
    source_checksum: str
    source_result_fingerprint: str | None
    columns: tuple[TableColumn, ...]
    rows: tuple[ViewRow, ...]
    statuses: tuple[StatusTag, ...] = ()
    notices: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        column_ids = tuple(column.column_id for column in self.columns)
        row_ids = tuple(row.row_id for row in self.rows)
        cell_ids = tuple(cell.cell_id for row in self.rows for cell in row.cells)
        for ids in (column_ids, row_ids, cell_ids):
            if len(ids) != len(set(ids)):
                raise ValueError("view column, row, and cell identities must be unique")
        if any(len(row.cells) != len(self.columns) for row in self.rows):
            raise ValueError("view rows must align exactly with their columns")


__all__ = [
    "DisplayCell",
    "SourceRef",
    "StatusTag",
    "TableColumn",
    "ViewKind",
    "ViewRow",
    "ViewScalar",
    "ViewSpec",
]
