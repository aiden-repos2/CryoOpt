"""Immutable SI direct heat-source inputs."""

from dataclasses import dataclass
from enum import StrEnum


class OriginKind(StrEnum):
    MEASURED = "measured"
    SOURCED_ESTIMATE = "sourced_estimate"
    ENGINEERING_ASSUMPTION = "engineering_assumption"


@dataclass(frozen=True, slots=True)
class DepositionFraction:
    stage_id: str
    fraction: float


@dataclass(frozen=True, slots=True)
class FixedHeatSource:
    source_id: str
    model_id: str
    model_version: str
    receiving_stage_id: str
    power_w: float
    category: str
    origin_kind: OriginKind
    source_note: str


@dataclass(frozen=True, slots=True)
class EmpiricalHeatSource:
    source_id: str
    model_id: str
    model_version: str
    receiving_stage_id: str
    power_w: float
    category: str
    origin_kind: OriginKind
    source_note: str
    validity_conditions: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CountedEmpiricalHeatSource:
    source_id: str
    model_id: str
    model_version: str
    receiving_stage_id: str
    power_per_line_w: float
    count: int
    category: str
    origin_kind: OriginKind
    source_note: str
    validity_conditions: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DcI2RSource:
    source_id: str
    model_id: str
    model_version: str
    deposition: tuple[DepositionFraction, ...]
    origin_kind: OriginKind
    source_note: str
    current_a: float
    resistance_ohm: float
    duty_factor: float


@dataclass(frozen=True, slots=True)
class DcViSource:
    source_id: str
    model_id: str
    model_version: str
    deposition: tuple[DepositionFraction, ...]
    origin_kind: OriginKind
    source_note: str
    voltage_v: float
    current_a: float
    duty_factor: float


@dataclass(frozen=True, slots=True)
class MeasuredRealPowerSource:
    source_id: str
    model_id: str
    model_version: str
    deposition: tuple[DepositionFraction, ...]
    origin_kind: OriginKind
    source_note: str
    average_power_w: float


type HeatSource = (
    FixedHeatSource
    | EmpiricalHeatSource
    | CountedEmpiricalHeatSource
    | DcI2RSource
    | DcViSource
    | MeasuredRealPowerSource
)
