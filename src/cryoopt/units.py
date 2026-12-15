"""Pint registry and explicit project-to-SI conversion boundary."""

from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from functools import lru_cache
from math import isfinite

from pint import DimensionalityError, UndefinedUnitError, UnitRegistry
from pint.errors import PintError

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
    "mol/s",
    "s",
    "J",
    "J/(mol*K^2)",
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


@lru_cache(maxsize=512)
def _affine_points(unit: str, target_unit: str) -> tuple[float, float] | None:
    """Reuse the unit conversion across paths without caching project values."""
    origin = UNIT_REGISTRY.Quantity(0.0, unit)
    if origin._is_logarithmic:
        return None
    return (
        origin.to(target_unit).magnitude,
        UNIT_REGISTRY.Quantity(1.0, unit).to(target_unit).magnitude,
    )


def to_si(value: float, unit: str, target_unit: str) -> float:
    """Convert a finite input to its required SI unit."""
    if not isfinite(value):
        raise UnitConversionError(value, unit, target_unit, "value is not finite")
    try:
        points = _affine_points(unit, target_unit)
        if points is None:
            result = float(
                UNIT_REGISTRY.Quantity(value, unit).to(target_unit).magnitude
            )
        else:
            result = _affine_conversion(value, *points)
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


@lru_cache(maxsize=64)
def _is_temperature_difference(unit: str) -> bool:
    canonical_unit = str(UNIT_REGISTRY.Unit(unit))
    return any(part.startswith("delta_") for part in canonical_unit.split())


def absolute_temperature_k(value: float, unit: str) -> float:
    """Convert an absolute temperature to kelvin and require T > 0."""
    temperature_k = to_si(value, unit, "K")
    if _is_temperature_difference(unit):
        raise UnitConversionError(
            value, unit, "K", "temperature difference is not absolute"
        )
    if temperature_k <= 0.0:
        raise UnitConversionError(
            value, unit, "K", "absolute temperature must exceed 0 K"
        )
    return temperature_k


@lru_cache(maxsize=256)
def _canonical_target(unit: str) -> str | None:
    for target_unit in CANONICAL_TARGET_UNITS:
        try:
            to_si(1.0, unit, target_unit)
        except UnitConversionError:
            continue
        return target_unit
    return None


def normalize_to_supported_si(value: float, unit: str) -> tuple[float, str]:
    """Normalize a supported dimension to its declared canonical unit."""
    if unit.strip() == "dB/m":
        return to_si(value, unit, "dB/m"), "dB/m"
    target = _canonical_target(unit)
    if target is not None:
        try:
            return to_si(value, unit, target), target
        except UnitConversionError:
            pass
    raise UnitConversionError(value, unit, "supported SI unit", "unsupported dimension")


def linear_magnitude_si(value: float, unit: str, *, relative: bool = False) -> float:
    """Validate linear zero-offset magnitude units and convert their value."""
    target = _base_unit(unit, require_linear=True)
    return to_si(value, unit, "dimensionless" if relative else target)


def quantity_bounds_in_order(
    lower_value: float,
    lower_unit: str,
    upper_value: float,
    upper_unit: str,
) -> bool:
    """Compare bounds without rounding a narrow interval down to zero."""
    target = _base_unit(lower_unit)
    lower = to_si(lower_value, lower_unit, target)
    upper = to_si(upper_value, upper_unit, target)
    if lower != upper:
        return lower < upper
    try:
        if UNIT_REGISTRY.Unit(lower_unit) == UNIT_REGISTRY.Unit(upper_unit):
            return lower_value <= upper_value
        converted = float(
            UNIT_REGISTRY.Quantity(upper_value, upper_unit).to(lower_unit).magnitude
        )
    except (ArithmeticError, AssertionError, PintError, ValueError) as exc:
        raise UnitConversionError(
            upper_value, upper_unit, lower_unit, str(exc)
        ) from exc
    if not isfinite(converted):
        raise UnitConversionError(
            upper_value, upper_unit, lower_unit, "bound conversion is not finite"
        )
    return lower_value <= converted


def _base_unit(unit: str, *, require_linear: bool = False) -> str:
    try:
        quantity = UNIT_REGISTRY.Quantity(1.0, unit)
        if require_linear and not quantity._is_multiplicative:
            raise ValueError("magnitude requires linear zero-offset units")
        return str(quantity.to_base_units().units)
    except (
        ArithmeticError,
        AssertionError,
        AttributeError,
        PintError,
        ValueError,
    ) as exc:
        raise UnitConversionError(1.0, unit, "compatible SI units", str(exc)) from exc
