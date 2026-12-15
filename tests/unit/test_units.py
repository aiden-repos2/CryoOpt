from decimal import ROUND_DOWN, Inexact, localcontext

import pytest

from cryoopt.units import (
    UnitConversionError,
    absolute_temperature_k,
    normalize_to_supported_si,
    to_si,
)


def test_explicit_units_convert_to_si() -> None:
    assert to_si(1.04, "mW", "W") == pytest.approx(0.00104)
    assert to_si(1.0, "cm^2", "m^2") == pytest.approx(0.0001)
    assert absolute_temperature_k(26.85, "degC") == pytest.approx(300.0)


def test_repeated_units_keep_each_magnitude_and_target_independent() -> None:
    assert normalize_to_supported_si(0.0, "degC") == (273.15, "K")
    assert normalize_to_supported_si(-10.0, "degC") == (263.15, "K")
    assert to_si(70.0, "degC", "degC") == 70.0
    assert normalize_to_supported_si(0.0, "dBm") == (0.001, "W")
    watts, unit = normalize_to_supported_si(30.0, "dBm")
    assert unit == "W" and watts == pytest.approx(1.0)
    with pytest.raises(UnitConversionError) as error:
        normalize_to_supported_si(float("inf"), "dBm")
    assert error.value.value == float("inf")
    assert error.value.target_unit == "supported SI unit"
    assert normalize_to_supported_si(0.0, "dBm") == (0.001, "W")


@pytest.mark.parametrize(
    ("value", "unit", "target"),
    [(1.0, "m", "W"), (1.0, "not_a_unit", "W")],
)
def test_incompatible_or_unknown_units_fail(
    value: float, unit: str, target: str
) -> None:
    with pytest.raises(UnitConversionError):
        to_si(value, unit, target)


def test_nonpositive_absolute_temperature_fails() -> None:
    with pytest.raises(UnitConversionError, match="must exceed 0 K"):
        absolute_temperature_k(0.0, "K")


@pytest.mark.parametrize("unit", ["delta_degC", "ΔdegC", "Δ°C", "(delta_degC)"])
def test_temperature_difference_aliases_cannot_be_absolute_temperatures(
    unit: str,
) -> None:
    with pytest.raises(UnitConversionError, match="difference is not absolute"):
        absolute_temperature_k(5.0, unit)


def test_logarithmic_attenuation_normalizes_without_dimension_probing() -> None:
    assert normalize_to_supported_si(0.3, "dB/m") == (0.3, "dB/m")
    with pytest.raises(UnitConversionError):
        to_si(1.0, "dB/m", "K")


@pytest.mark.parametrize(
    ("value", "unit", "expected_w"),
    [
        (-10.0, "dBm", 0.0001),
        (0.0, "dBm", 0.001),
        (10.0, "dBm", 0.01),
        (20.0, "dBm", 0.1),
        (10.0, "dBW", 10.0),
    ],
)
def test_logarithmic_power_uses_the_exponential_conversion(
    value: float, unit: str, expected_w: float
) -> None:
    assert to_si(value, unit, "W") == pytest.approx(expected_w, rel=1e-14)


def test_normalization_is_independent_of_callers_decimal_context() -> None:
    with localcontext() as caller_context:
        caller_context.prec = 4
        caller_context.rounding = ROUND_DOWN
        caller_context.traps[Inexact] = True

        assert to_si(1.23456789, "A", "A") == 1.23456789
        assert to_si(1.04, "mW", "W") == 0.00104
        assert absolute_temperature_k(26.85, "degC") == 300.0
        assert caller_context.prec == 4
        assert caller_context.rounding == ROUND_DOWN
        assert caller_context.traps[Inexact]
