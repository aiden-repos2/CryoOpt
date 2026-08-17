import math

import pytest

from cryoopt.physics.errors import ModelInputError
from cryoopt.physics.quantum import (
    bose_occupation,
    excited_state_population,
    qubit_temperature_limit_k,
    readout_temperature_limit_k,
)
from cryoopt.units import to_si


@pytest.mark.parametrize(
    ("budget", "reported_limit_mk"),
    [(0.001, 19.89), (0.005, 25.95), (0.01, 29.89)],
)
def test_population_limits_reproduce_rounded_paper_values(
    budget: float, reported_limit_mk: float
) -> None:
    limit_k = qubit_temperature_limit_k(2.862e9, budget)

    assert limit_k * 1e3 == pytest.approx(reported_limit_mk, abs=0.015)
    assert excited_state_population(2.862e9, limit_k) == pytest.approx(budget)


def test_photon_occupation_and_inverse_agree_across_unit_choices() -> None:
    frequency_hz = to_si(5.85, "GHz", "Hz")
    temperature_k = to_si(30.0, "mK", "K")
    occupation = bose_occupation(frequency_hz, temperature_k)

    assert readout_temperature_limit_k(frequency_hz, occupation) == pytest.approx(
        temperature_k
    )
    assert excited_state_population(frequency_hz, temperature_k) == pytest.approx(
        excited_state_population(to_si(5850.0, "MHz", "Hz"), temperature_k)
    )


def test_zero_temperature_and_large_exponent_have_finite_limits() -> None:
    assert excited_state_population(5.0e9, 0.0) == 0.0
    assert bose_occupation(5.0e9, 0.0) == 0.0
    assert excited_state_population(5.0e9, 1.0e-9) == 0.0
    assert bose_occupation(5.0e9, 1.0e-9) == 0.0


@pytest.mark.parametrize("frequency_hz", [0.0, -1.0, math.inf])
def test_frequency_must_be_positive_and_finite(frequency_hz: float) -> None:
    with pytest.raises(ModelInputError, match="frequency") as error:
        excited_state_population(frequency_hz, 0.02)

    assert error.value.code == "QNT_FREQUENCY_INVALID"


@pytest.mark.parametrize("budget", [0.0, 0.5, 1.0, math.nan])
def test_invalid_population_budgets_fail(budget: float) -> None:
    with pytest.raises(ModelInputError) as error:
        qubit_temperature_limit_k(5.0e9, budget)

    assert error.value.code == "QNT_BUDGET_INVALID"


@pytest.mark.parametrize("budget", [0.0, -1.0, math.inf])
def test_invalid_photon_budgets_fail(budget: float) -> None:
    with pytest.raises(ModelInputError) as error:
        readout_temperature_limit_k(5.0e9, budget)

    assert error.value.code == "QNT_BUDGET_INVALID"


def test_negative_device_temperature_fails_without_changing_stage_rule() -> None:
    with pytest.raises(ModelInputError) as error:
        bose_occupation(5.0e9, -0.001)

    assert error.value.code == "QNT_TEMPERATURE_INVALID"
