"""Pint registry and explicit project-to-SI conversion boundary."""

from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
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
        quantity = UNIT_REGISTRY.Quantity(value, unit)
        # Pint distinguishes logarithmic converters on quantities; their
        # exponential conversion cannot be reconstructed from zero and one.
        if quantity._is_logarithmic:
            result = float(quantity.to(target_unit).magnitude)
        else:
            zero = UNIT_REGISTRY.Quantity(0.0, unit).to(target_unit).magnitude
            one = UNIT_REGISTRY.Quantity(1.0, unit).to(target_unit).magnitude
            result = _affine_conversion(value, zero, one)
    except (
        ArithmeticError,
        AssertionError,
        DimensionalityError,
        UndefinedUnitError,
        ValueError,
    ) as exc:
        # Pint asserts while probing some incompatible logarithmic compound units.
        raise UnitConversionError(value, unit, target_unit, str(exc)) from exc
    if not isfinite(result):
        raise UnitConversionError(value, unit, target_unit, "conversion is not finite")
    return 0.0 if result == 0.0 else result


def _affine_conversion(value: float, zero: float, one: float) -> float:
    # Decimal text preserves equivalent authored units; the caller's Decimal
    # precision and rounding must not change scientific input fingerprints.
    with localcontext(Context(prec=28)):
        offset = Decimal(str(zero))
        scale = Decimal(str(one)) - offset
        return float(offset + Decimal(str(value)) * scale)


def absolute_temperature_k(value: float, unit: str) -> float:
    """Convert an absolute temperature to kelvin and require T > 0."""
    temperature_k = to_si(value, unit, "K")
    canonical_unit = str(UNIT_REGISTRY.Unit(unit))
    if any(part.startswith("delta_") for part in canonical_unit.split()):
        raise UnitConversionError(
            value, unit, "K", "temperature difference is not absolute"
        )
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
