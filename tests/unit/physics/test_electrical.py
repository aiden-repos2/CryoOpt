import math

import pytest

from cryoopt.domain.sources import (
    DcI2RSource,
    DcViSource,
    MeasuredRealPowerSource,
    OriginKind,
)
from cryoopt.physics.electrical import electrical_power_w, rf_power_metrics
from cryoopt.physics.errors import ModelInputError

ORIGIN = OriginKind.ENGINEERING_ASSUMPTION


def test_electrical_authorities_match_analytical_power() -> None:
    i2r = DcI2RSource(
        "i2r", "SM-ELC-001", "1.0.0", (), ORIGIN, "Synthetic.", 2.0, 3.0, 0.25
    )
    vi = DcViSource(
        "vi", "SM-ELC-001", "1.0.0", (), ORIGIN, "Synthetic.", 6.0, 2.0, 0.5
    )
    measured = MeasuredRealPowerSource(
        "measured", "SM-ELC-001", "1.0.0", (), ORIGIN, "Synthetic.", 0.125
    )

    assert electrical_power_w(i2r) == 3.0
    assert electrical_power_w(vi) == 6.0
    assert electrical_power_w(measured) == 0.125


def test_zero_rf_attenuation_preserves_all_input_power() -> None:
    result = rf_power_metrics(0.0, 0.25)

    assert result.output_power_w == 0.25
    assert result.lost_power_w == 0.0


def test_known_rf_attenuation_matches_decibel_definition() -> None:
    result = rf_power_metrics(20.0, 0.25)

    assert result.output_power_w == pytest.approx(0.25 * 10.0**-2)
    assert result.lost_power_w == pytest.approx(0.25 - result.output_power_w)


def test_rf_small_loss_uses_cancellation_resistant_limit() -> None:
    attenuation_db = 1.0e-14
    input_power_w = 1.0
    exponent = attenuation_db * math.log(10.0) / 10.0

    result = rf_power_metrics(attenuation_db, input_power_w)

    assert result.lost_power_w > 0.0
    assert result.lost_power_w / (input_power_w * exponent) == pytest.approx(
        1.0, rel=1.0e-14
    )
    assert result.output_power_w + result.lost_power_w == pytest.approx(input_power_w)


@pytest.mark.parametrize(
    "source",
    [
        DcI2RSource(
            "negative-current",
            "SM-ELC-001",
            "1.0.0",
            (),
            ORIGIN,
            "Synthetic.",
            -1.0,
            1.0,
            1.0,
        ),
        DcViSource(
            "invalid-duty",
            "SM-ELC-001",
            "1.0.0",
            (),
            ORIGIN,
            "Synthetic.",
            1.0,
            1.0,
            2.0,
        ),
    ],
)
def test_electrical_source_inputs_are_validated_individually(
    source: DcI2RSource | DcViSource,
) -> None:
    with pytest.raises(ModelInputError) as exc_info:
        electrical_power_w(source)

    assert exc_info.value.code == "ELC_INPUT_OUT_OF_RANGE"


def test_invalid_rf_domain_is_rejected() -> None:
    with pytest.raises(ModelInputError) as exc_info:
        rf_power_metrics(-1.0, 1.0)

    assert exc_info.value.code == "ELC_INPUT_OUT_OF_RANGE"


@pytest.mark.parametrize(
    ("source", "operation"),
    [
        (
            DcI2RSource(
                "overflow-i2r",
                "SM-ELC-001",
                "1.0.0",
                (),
                ORIGIN,
                "Synthetic.",
                1.0e200,
                1.0,
                1.0,
            ),
            "dc_i2r",
        ),
        (
            DcViSource(
                "overflow-vi",
                "SM-ELC-001",
                "1.0.0",
                (),
                ORIGIN,
                "Synthetic.",
                1.0e308,
                2.0,
                1.0,
            ),
            "dc_vi",
        ),
    ],
)
def test_finite_inputs_cannot_overflow_electrical_power(
    source: DcI2RSource | DcViSource, operation: str
) -> None:
    with pytest.raises(ModelInputError) as exc_info:
        electrical_power_w(source)

    assert exc_info.value.code == "ELC_INPUT_OUT_OF_RANGE"
    assert exc_info.value.context["operation"] == operation


def test_extreme_finite_attenuation_retains_finite_rf_limits() -> None:
    result = rf_power_metrics(1.0e308, 1.0e308)

    assert result.output_power_w == 0.0
    assert result.lost_power_w == 1.0e308
    assert all(
        math.isfinite(value) for value in (result.output_power_w, result.lost_power_w)
    )


@pytest.mark.parametrize(("resistance_ohm", "duty_factor"), [(0.0, 1.0), (1.0, 0.0)])
def test_zero_i2r_factor_preserves_exact_zero_for_large_finite_current(
    resistance_ohm: float, duty_factor: float
) -> None:
    source = DcI2RSource(
        "zero-power", "SM-ELC-001", "1.0.0", (), ORIGIN, "Synthetic.",
        1.0e200, resistance_ohm, duty_factor,
    )
    assert electrical_power_w(source) == 0.0
