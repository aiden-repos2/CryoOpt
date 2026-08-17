"""Hand-calculated cost cases and rejected accounting inputs."""

import pytest

from cryoopt.physics.costs import (
    annual_electricity_cost,
    item_total,
    ownership_cost,
)


def test_supplied_power_and_horizon() -> None:
    capital = item_total((80_000.0, 20_000.0))
    annual = annual_electricity_cost(2_000.0, 4_000.0, 0.15)
    assert annual == pytest.approx(1_200.0)
    assert ownership_cost(capital, annual + 300.0, 5.0) == pytest.approx(107_500.0)


@pytest.mark.parametrize("hours", (-1.0, 9_000.0, float("nan")))
def test_invalid_annual_hours(hours: float) -> None:
    with pytest.raises(ValueError):
        annual_electricity_cost(1_000.0, hours, 0.1)
