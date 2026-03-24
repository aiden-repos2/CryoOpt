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


def test_logarithmic_attenuation_normalizes_without_dimension_probing() -> None:
    assert normalize_to_supported_si(0.3, "dB/m") == (0.3, "dB/m")
    with pytest.raises(UnitConversionError):
        to_si(1.0, "dB/m", "K")
