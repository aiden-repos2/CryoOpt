"""Non-extrapolating cooling-capacity evaluation."""

import math
from itertools import pairwise

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.optimize import brentq

from cryoopt.domain.curves import CapacityCurve, ConstantCapacity, TabulatedCapacity
from cryoopt.physics.errors import ModelInputError


def evaluate_capacity_w(curve: CapacityCurve, temperature_k: float) -> float:
    """Evaluate a capacity record at one prescribed temperature."""
    if not math.isfinite(temperature_k):
        raise ModelInputError("CAP_NONFINITE_INPUT", "temperature must be finite")
    if temperature_k <= 0.0:
        raise ModelInputError(
            "CAP_TEMPERATURE_NONPOSITIVE",
            "temperature must be positive",
            context={"supplied_temperature_k": temperature_k, "allowed_minimum_k": 0.0},
        )
    if isinstance(curve, ConstantCapacity):
        if not curve.temperature_range.minimum_k <= temperature_k <= (
            curve.temperature_range.maximum_k
        ):
            raise ModelInputError(
                "CAP_TEMPERATURE_OUT_OF_DOMAIN",
                "temperature is outside the capacity domain",
                context={
                    "supplied_temperature_k": temperature_k,
                    "allowed_minimum_k": curve.temperature_range.minimum_k,
                    "allowed_maximum_k": curve.temperature_range.maximum_k,
                },
            )
        value = curve.capacity_w
    else:
        value = _evaluate_table(curve, temperature_k)
    if not math.isfinite(value) or value < 0.0:
        raise ModelInputError(
            "CAP_RESULT_INVALID",
            "capacity result is invalid",
            context={"supplied_temperature_k": temperature_k},
        )
    return value


def _evaluate_table(curve: TabulatedCapacity, temperature_k: float) -> float:
    if len(curve.knots) < 2:
        raise ModelInputError(
            "CAP_TABLE_INVALID",
            "capacity needs two knots",
            context={"knot_count": len(curve.knots), "required_minimum": 2},
        )
    temperatures = tuple(knot.temperature_k for knot in curve.knots)
    capacities = tuple(knot.capacity_w for knot in curve.knots)
    if any(
        not math.isfinite(temperature) or temperature <= 0.0
        for temperature in temperatures
    ) or any(not math.isfinite(capacity) or capacity < 0.0 for capacity in capacities):
        raise ModelInputError("CAP_TABLE_INVALID", "capacity knots are invalid")
    if any(right <= left for left, right in pairwise(temperatures)):
        raise ModelInputError(
            "CAP_TABLE_INVALID", "capacity temperatures must increase"
        )
    if not temperatures[0] <= temperature_k <= temperatures[-1]:
        raise ModelInputError(
            "CAP_TEMPERATURE_OUT_OF_DOMAIN",
            "temperature is outside the capacity table",
            context={
                "supplied_temperature_k": temperature_k,
                "allowed_minimum_k": temperatures[0],
                "allowed_maximum_k": temperatures[-1],
            },
        )
    try:
        with np.errstate(over="raise", divide="raise", invalid="raise"):
            interpolator = PchipInterpolator(
                temperatures, capacities, extrapolate=False
            )
            return float(interpolator(temperature_k))
    except (ArithmeticError, ValueError) as error:
        raise ModelInputError(
            "CAP_RESULT_INVALID",
            "capacity interpolation exceeds the finite numerical domain",
            context={
                "supplied_temperature_k": temperature_k,
                "operation": "capacity_interpolation",
                "failure": type(error).__name__,
            },
        ) from error


def invert_incremental_table_k(
    curve: TabulatedCapacity, loads_w: tuple[float, ...]
) -> tuple[float, ...]:
    """Invert the forward PCHIP only where it is strictly increasing."""
    temperatures = tuple(knot.temperature_k for knot in curve.knots)
    powers = tuple(knot.capacity_w for knot in curve.knots)
    if any(b <= a for a, b in pairwise(powers)):
        raise ValueError("The original curve has no unique increasing inverse.")
    if any(not powers[0] <= load <= powers[-1] for load in loads_w):
        raise ValueError("The original curve does not cover every held-out load.")
    with np.errstate(over="raise", divide="raise", invalid="raise"):
        forward = PchipInterpolator(temperatures, powers, extrapolate=False)

        def inverse(load: float) -> float:
            if load == powers[0]:
                return temperatures[0]
            if load == powers[-1]:
                return temperatures[-1]
            return float(
                brentq(
                    lambda t: float(forward(t)) - load,
                    temperatures[0],
                    temperatures[-1],
                )
            )

        return tuple(inverse(load) for load in loads_w)
