"""Two-surface diffuse-gray enclosure radiation."""

import math

from cryoopt.constants import STEFAN_BOLTZMANN_W_M2_K4
from cryoopt.physics.errors import ModelInputError


def radiative_heat_w(
    temperature_a_k: float,
    temperature_b_k: float,
    area_a_m2: float,
    area_b_m2: float,
    emissivity_a: float,
    emissivity_b: float,
    view_factor_a_to_b: float,
) -> float:
    """Return nonnegative net exchange for a valid two-surface enclosure."""
    values = (
        temperature_a_k,
        temperature_b_k,
        area_a_m2,
        area_b_m2,
        emissivity_a,
        emissivity_b,
        view_factor_a_to_b,
    )
    if not all(math.isfinite(value) for value in values):
        raise ModelInputError("RAD_NONFINITE_INPUT", "inputs must be finite")
    if temperature_a_k <= 0.0 or temperature_b_k <= 0.0:
        raise ModelInputError(
            "RAD_TEMPERATURE_NONPOSITIVE",
            "temperatures must be positive",
            context={
                "temperature_a_k": temperature_a_k,
                "temperature_b_k": temperature_b_k,
                "allowed_minimum_k": 0.0,
            },
        )
    if area_a_m2 <= 0.0 or area_b_m2 <= 0.0:
        raise ModelInputError(
            "RAD_AREA_NONPOSITIVE",
            "areas must be positive",
            context={"area_a_m2": area_a_m2, "area_b_m2": area_b_m2},
        )
    if not 0.0 < emissivity_a <= 1.0 or not 0.0 < emissivity_b <= 1.0:
        raise ModelInputError(
            "RAD_EMISSIVITY_OUT_OF_RANGE",
            "emissivities must be in (0, 1]",
            context={
                "emissivity_a": emissivity_a,
                "emissivity_b": emissivity_b,
                "allowed_minimum_exclusive": 0.0,
                "allowed_maximum": 1.0,
            },
        )
    reciprocal = area_a_m2 * view_factor_a_to_b / area_b_m2
    if not 0.0 < view_factor_a_to_b <= 1.0 or not 0.0 < reciprocal <= 1.0:
        raise ModelInputError(
            "RAD_VIEW_FACTOR_OUT_OF_RANGE",
            "supplied and reciprocal view factors must be in (0, 1]",
            context={
                "supplied_view_factor": view_factor_a_to_b,
                "reciprocal_view_factor": reciprocal,
                "allowed_minimum_exclusive": 0.0,
                "allowed_maximum": 1.0,
            },
        )
    if temperature_a_k == temperature_b_k:
        return 0.0
    try:
        resistance_m2 = (
            (1.0 - emissivity_a) / (area_a_m2 * emissivity_a)
            + 1.0 / (area_a_m2 * view_factor_a_to_b)
            + (1.0 - emissivity_b) / (area_b_m2 * emissivity_b)
        )
        hot_k = max(temperature_a_k, temperature_b_k)
        cold_k = min(temperature_a_k, temperature_b_k)
        fourth_power_delta = (
            (hot_k - cold_k) * (hot_k + cold_k) * (hot_k * hot_k + cold_k * cold_k)
        )
        heat_w = STEFAN_BOLTZMANN_W_M2_K4 * fourth_power_delta / resistance_m2
    except ArithmeticError as error:
        raise _nonfinite_result_error(type(error).__name__) from error
    if (
        not math.isfinite(resistance_m2)
        or resistance_m2 <= 0.0
        or not math.isfinite(fourth_power_delta)
        or not math.isfinite(heat_w)
        or heat_w < 0.0
    ):
        raise _nonfinite_result_error("nonfinite_or_negative_result")
    return heat_w


def _nonfinite_result_error(failure: str) -> ModelInputError:
    return ModelInputError(
        "RAD_NONFINITE_RESULT",
        "radiation inputs exceed the finite numerical result domain",
        context={"operation": "radiative_heat_w", "failure": failure},
    )
