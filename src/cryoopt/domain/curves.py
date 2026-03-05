"""Immutable SI curve inputs."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TemperatureRange:
    minimum_k: float
    maximum_k: float


@dataclass(frozen=True, slots=True)
class ConstantCapacity:
    capacity_w: float
    temperature_range: TemperatureRange


@dataclass(frozen=True, slots=True)
class CapacityKnot:
    temperature_k: float
    capacity_w: float


@dataclass(frozen=True, slots=True)
class TabulatedCapacity:
    knots: tuple[CapacityKnot, ...]


type CapacityCurve = ConstantCapacity | TabulatedCapacity


@dataclass(frozen=True, slots=True)
class ConstantConductivity:
    conductivity_w_m_k: float
    temperature_range: TemperatureRange


@dataclass(frozen=True, slots=True)
class ConductivityKnot:
    temperature_k: float
    conductivity_w_m_k: float


@dataclass(frozen=True, slots=True)
class TabulatedConductivity:
    knots: tuple[ConductivityKnot, ...]


type ConductivityCurve = ConstantConductivity | TabulatedConductivity
