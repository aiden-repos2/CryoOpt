"""Equilibrium quantum occupations and their conditional temperature limits."""

import math

from cryoopt.constants import BOLTZMANN_CONSTANT_J_K, PLANCK_CONSTANT_J_S
from cryoopt.physics.errors import ModelInputError


def excited_state_population(frequency_hz: float, temperature_k: float) -> float:
    """Return the equilibrium excited fraction of a two-level system."""
    energy_k = _energy_temperature_k(frequency_hz)
    _check_temperature(temperature_k)
    if temperature_k == 0.0:
        return 0.0
    exponent = energy_k / temperature_k
    decay = math.exp(-exponent)
    return decay / (1.0 + decay)


def bose_occupation(frequency_hz: float, temperature_k: float) -> float:
    """Return the equilibrium photon occupation at a linear frequency in Hz."""
    energy_k = _energy_temperature_k(frequency_hz)
    _check_temperature(temperature_k)
    if temperature_k == 0.0:
        return 0.0
    exponent = energy_k / temperature_k
    if exponent > 700.0:
        decay = math.exp(-exponent)
        return decay / (1.0 - decay)
    if exponent == 0.0:
        raise ModelInputError(
            "QNT_RESULT_INVALID", "photon occupation exceeds finite range"
        )
    occupation = 1.0 / math.expm1(exponent)
    if not math.isfinite(occupation):
        raise ModelInputError(
            "QNT_RESULT_INVALID", "photon occupation exceeds finite range"
        )
    return occupation


def qubit_temperature_limit_k(frequency_hz: float, population_budget: float) -> float:
    """Invert the two-level population budget, which must be below one half."""
    energy_k = _energy_temperature_k(frequency_hz)
    if not math.isfinite(population_budget) or not 0.0 < population_budget < 0.5:
        raise ModelInputError(
            "QNT_BUDGET_INVALID", "population budget must lie between zero and one half"
        )
    denominator = math.log1p(-population_budget) - math.log(population_budget)
    return _finite_limit(energy_k / denominator)


def readout_temperature_limit_k(frequency_hz: float, occupation_budget: float) -> float:
    """Invert a positive equilibrium photon occupation budget."""
    energy_k = _energy_temperature_k(frequency_hz)
    if not math.isfinite(occupation_budget) or occupation_budget <= 0.0:
        raise ModelInputError(
            "QNT_BUDGET_INVALID", "occupation budget must be positive"
        )
    if occupation_budget >= 1.0:
        denominator = math.log1p(1.0 / occupation_budget)
    else:
        denominator = math.log1p(occupation_budget) - math.log(occupation_budget)
    return _finite_limit(energy_k / denominator)


def _energy_temperature_k(frequency_hz: float) -> float:
    if not math.isfinite(frequency_hz) or frequency_hz <= 0.0:
        raise ModelInputError(
            "QNT_FREQUENCY_INVALID", "frequency must be positive and finite"
        )
    energy_k = (PLANCK_CONSTANT_J_S / BOLTZMANN_CONSTANT_J_K) * frequency_hz
    if not math.isfinite(energy_k) or energy_k <= 0.0:
        raise ModelInputError(
            "QNT_RESULT_INVALID", "frequency is outside the finite model range"
        )
    return energy_k


def _check_temperature(temperature_k: float) -> None:
    if not math.isfinite(temperature_k) or temperature_k < 0.0:
        raise ModelInputError(
            "QNT_TEMPERATURE_INVALID",
            "device temperature must be finite and nonnegative",
        )


def _finite_limit(value: float) -> float:
    if not math.isfinite(value) or value <= 0.0:
        raise ModelInputError(
            "QNT_RESULT_INVALID", "temperature limit exceeds finite model range"
        )
    return value
