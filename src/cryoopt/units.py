"""Pint registry and explicit project-to-SI conversion boundary."""

from dataclasses import dataclass
from decimal import Decimal
from math import isfinite

from pint import DimensionalityError, UndefinedUnitError, UnitRegistry

UNIT_REGISTRY: UnitRegistry[float] = UnitRegistry(autoconvert_offset_to_baseunit=True)

CANONICAL_TARGET_UNITS = (
    "K",
    "W/(m*K)",
    "kg/m^3",
    "m/s",
    "m^2",
    "W",
    "ohm",
    "V",
    "A",
    "Hz",
    "m",
    "dB/m",
)


@dataclass(frozen=True, slots=True)
class UnitConversionError(ValueError):
    value: float
    unit: str
    target_unit: str
    reason: str

    def __str__(self) -> str:
        return (
            f"cannot convert {self.value!r} {self.unit!r} "
            f"to {self.target_unit}: {self.reason}"
        )


def to_si(value: float, unit: str, target_unit: str) -> float:
    """Convert a finite input to its required SI unit."""
    if not isfinite(value):
        raise UnitConversionError(value, unit, target_unit, "value is not finite")
    try:
        zero = UNIT_REGISTRY.Quantity(0.0, unit).to(target_unit).magnitude
        one = UNIT_REGISTRY.Quantity(1.0, unit).to(target_unit).magnitude
    except (
        AssertionError,
        DimensionalityError,
        UndefinedUnitError,
        ValueError,
    ) as exc:
        # Pint asserts while probing some incompatible logarithmic compound units.
        raise UnitConversionError(value, unit, target_unit, str(exc)) from exc
    # Apply Pint's affine conversion with decimal text values so equivalent
    # authored units normalize to the same binary64 fingerprint input.
    offset = Decimal(str(zero))
    scale = Decimal(str(one)) - offset
    result = float(offset + Decimal(str(value)) * scale)
    if not isfinite(result):
        raise UnitConversionError(value, unit, target_unit, "conversion is not finite")
    return 0.0 if result == 0.0 else result


def absolute_temperature_k(value: float, unit: str) -> float:
    """Convert an absolute temperature to kelvin and require T > 0."""
    if unit.strip().lower().startswith("delta_"):
        raise UnitConversionError(
            value, unit, "K", "temperature difference is not absolute"
        )
    temperature_k = to_si(value, unit, "K")
    if temperature_k <= 0.0:
        raise UnitConversionError(
            value, unit, "K", "absolute temperature must exceed 0 K"
        )
    return temperature_k


def normalize_to_supported_si(value: float, unit: str) -> tuple[float, str]:
    """Normalize a supported dimension to its declared canonical unit."""
    if unit.strip() == "dB/m":
        return to_si(value, unit, "dB/m"), "dB/m"
    for target_unit in CANONICAL_TARGET_UNITS:
        try:
            return to_si(value, unit, target_unit), target_unit
        except UnitConversionError:
            continue
    raise UnitConversionError(value, unit, "supported SI unit", "unsupported dimension")
