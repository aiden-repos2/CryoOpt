"""Electrical dissipation and reference RF bookkeeping."""

import math
from dataclasses import dataclass

from cryoopt.domain.sources import DcI2RSource, DcViSource, MeasuredRealPowerSource
from cryoopt.physics.errors import ModelInputError


@dataclass(frozen=True, slots=True)
class RfPowerMetrics:
    attenuation_db: float
    input_power_w: float
    output_power_w: float
    lost_power_w: float


def electrical_power_w(
    source: DcI2RSource | DcViSource | MeasuredRealPowerSource,
) -> float:
    """Return duty-averaged DC or measured real power."""
    if isinstance(source, DcI2RSource):
        _validate_finite(source.duty_factor, source.current_a, source.resistance_ohm)
        if (
            not 0.0 <= source.duty_factor <= 1.0
            or source.current_a < 0.0
            or source.resistance_ohm < 0.0
        ):
            raise ModelInputError(
                "ELC_INPUT_OUT_OF_RANGE", "I2R inputs are outside their domains"
            )
        value = source.duty_factor * source.current_a**2 * source.resistance_ohm
    elif isinstance(source, DcViSource):
        _validate_finite(source.duty_factor, source.voltage_v, source.current_a)
        if (
            not 0.0 <= source.duty_factor <= 1.0
            or source.voltage_v < 0.0
            or source.current_a < 0.0
        ):
            raise ModelInputError(
                "ELC_INPUT_OUT_OF_RANGE", "VI inputs are outside their domains"
            )
        value = source.duty_factor * source.voltage_v * source.current_a
    else:
        _validate_finite(source.average_power_w)
        if source.average_power_w < 0.0:
            raise ModelInputError(
                "ELC_INPUT_OUT_OF_RANGE", "measured power cannot be negative"
            )
        value = source.average_power_w
    return value


def rf_power_metrics(
    attenuation_db: float, input_power_w: float
) -> RfPowerMetrics:
    """Evaluate an RF power-ratio trade case without assigning heat."""
    if not math.isfinite(attenuation_db) or not math.isfinite(input_power_w):
        raise ModelInputError("ELC_NONFINITE_INPUT", "RF inputs must be finite")
    if attenuation_db < 0.0 or input_power_w < 0.0:
        raise ModelInputError(
            "ELC_INPUT_OUT_OF_RANGE", "RF inputs cannot be negative"
        )
    exponent = attenuation_db * math.log(10.0) / 10.0
    output_w = input_power_w * math.exp(-exponent)
    lost_w = input_power_w * -math.expm1(-exponent)
    return RfPowerMetrics(attenuation_db, input_power_w, output_w, lost_w)


def _validate_finite(*values: float) -> None:
    if not all(math.isfinite(value) for value in values):
        raise ModelInputError("ELC_NONFINITE_INPUT", "electrical inputs must be finite")
