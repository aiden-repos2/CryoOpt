"""One-dimensional conduction with the NUM-001 table policy."""

import math
from itertools import pairwise

from cryoopt.domain.curves import (
    ConductivityCurve,
    ConstantConductivity,
    TabulatedConductivity,
)
from cryoopt.physics.errors import ModelInputError


def conductive_heat_w(
    hot_temperature_k: float,
    cold_temperature_k: float,
    length_m: float,
    area_m2: float,
    path_count: int,
    conductivity: ConductivityCurve,
) -> float:
    """Return nonnegative steady heat current through parallel uniform paths."""
    _validate_inputs(
        hot_temperature_k, cold_temperature_k, length_m, area_m2, path_count
    )
    upper_k = max(hot_temperature_k, cold_temperature_k)
    lower_k = min(hot_temperature_k, cold_temperature_k)
    try:
        integral = _conductivity_integral(conductivity, lower_k, upper_k)
        if upper_k == lower_k:
            return 0.0
        heat_w = path_count * area_m2 * integral / length_m
    except ModelInputError:
        raise
    except (ArithmeticError, ValueError) as error:
        raise ModelInputError(
            "CND_PROPERTY_TABLE_INVALID",
            "conductivity evaluation exceeded the numerical domain",
            context={
                "operation": "conductive_heat_w",
                "failure": type(error).__name__,
            },
        ) from error
    if not math.isfinite(heat_w) or heat_w < 0.0:
        raise ModelInputError(
            "CND_PROPERTY_TABLE_INVALID",
            "conductivity evaluation produced an invalid heat result",
            context={
                "operation": "conductive_heat_w",
                "failure": "nonfinite_or_negative_result",
            },
        )
    return heat_w


def _conductivity_integral(
    curve: ConductivityCurve, lower_k: float, upper_k: float
) -> float:
    if isinstance(curve, ConstantConductivity):
        domain = curve.temperature_range
        values = (
            curve.conductivity_w_m_k,
            domain.minimum_k,
            domain.maximum_k,
        )
        if (
            not all(math.isfinite(value) for value in values)
            or curve.conductivity_w_m_k <= 0.0
            or domain.minimum_k <= 0.0
            or domain.maximum_k <= domain.minimum_k
        ):
            raise ModelInputError(
                "CND_PROPERTY_TABLE_INVALID",
                "constant conductivity record is invalid",
                context={
                    "conductivity_w_m_k": curve.conductivity_w_m_k,
                    "domain_minimum_k": domain.minimum_k,
                    "domain_maximum_k": domain.maximum_k,
                },
            )
        if lower_k < domain.minimum_k or upper_k > domain.maximum_k:
            raise ModelInputError(
                "CND_PROPERTY_OUT_OF_DOMAIN",
                "temperature interval is outside the conductivity domain",
                context={
                    "requested_minimum_k": lower_k,
                    "requested_maximum_k": upper_k,
                    "allowed_minimum_k": domain.minimum_k,
                    "allowed_maximum_k": domain.maximum_k,
                },
            )
        return curve.conductivity_w_m_k * (upper_k - lower_k)
    return _tabulated_integral(curve, lower_k, upper_k)


def _tabulated_integral(
    curve: TabulatedConductivity, lower_k: float, upper_k: float
) -> float:
    knots = curve.knots
    if len(knots) < 2 or any(
        not math.isfinite(knot.temperature_k)
        or not math.isfinite(knot.conductivity_w_m_k)
        or knot.temperature_k <= 0.0
        or knot.conductivity_w_m_k <= 0.0
        for knot in knots
    ):
        raise ModelInputError(
            "CND_PROPERTY_TABLE_INVALID",
            "conductivity knots are invalid",
            context={"knot_count": len(knots)},
        )
    if any(
        right.temperature_k <= left.temperature_k for left, right in pairwise(knots)
    ):
        raise ModelInputError(
            "CND_PROPERTY_TABLE_INVALID", "conductivity temperatures must increase"
        )
    if lower_k < knots[0].temperature_k or upper_k > knots[-1].temperature_k:
        raise ModelInputError(
            "CND_PROPERTY_OUT_OF_DOMAIN",
            "temperature interval is outside the conductivity table",
            context={
                "requested_minimum_k": lower_k,
                "requested_maximum_k": upper_k,
                "allowed_minimum_k": knots[0].temperature_k,
                "allowed_maximum_k": knots[-1].temperature_k,
            },
        )
    parts = [
        _integrate_power_law(
            left.temperature_k,
            left.conductivity_w_m_k,
            right.temperature_k,
            right.conductivity_w_m_k,
            max(lower_k, left.temperature_k),
            min(upper_k, right.temperature_k),
        )
        for left, right in pairwise(knots)
        if max(lower_k, left.temperature_k) < min(upper_k, right.temperature_k)
    ]
    return math.fsum(parts)


def _integrate_power_law(
    knot_a_k: float,
    conductivity_a: float,
    knot_b_k: float,
    conductivity_b: float,
    lower_k: float,
    upper_k: float,
) -> float:
    exponent = math.log(conductivity_b / conductivity_a) / math.log(knot_b_k / knot_a_k)
    conductivity_lower = conductivity_a * math.exp(
        exponent * math.log(lower_k / knot_a_k)
    )
    log_ratio = math.log1p((upper_k - lower_k) / lower_k)
    scaled = (exponent + 1.0) * log_ratio
    exprel = math.expm1(scaled) / scaled if scaled != 0.0 else 1.0
    return conductivity_lower * lower_k * log_ratio * exprel


def _validate_inputs(
    temperature_a_k: float,
    temperature_b_k: float,
    length_m: float,
    area_m2: float,
    path_count: int,
) -> None:
    if not all(
        math.isfinite(value)
        for value in (temperature_a_k, temperature_b_k, length_m, area_m2)
    ):
        raise ModelInputError("CND_NONFINITE_INPUT", "inputs must be finite")
    if temperature_a_k <= 0.0 or temperature_b_k <= 0.0:
        raise ModelInputError(
            "CND_TEMPERATURE_NONPOSITIVE",
            "temperatures must be positive",
            context={
                "temperature_a_k": temperature_a_k,
                "temperature_b_k": temperature_b_k,
                "allowed_minimum_k": 0.0,
            },
        )
    if length_m <= 0.0 or area_m2 <= 0.0 or path_count <= 0:
        raise ModelInputError(
            "CND_GEOMETRY_NONPOSITIVE",
            "geometry and path count must be positive",
            context={
                "length_m": length_m,
                "area_m2": area_m2,
                "path_count": path_count,
            },
        )
