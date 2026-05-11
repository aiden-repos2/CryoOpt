import math

import pytest

from cryoopt.domain.curves import (
    CapacityKnot,
    ConstantCapacity,
    TabulatedCapacity,
    TemperatureRange,
)
from cryoopt.physics.capacity import evaluate_capacity_w
from cryoopt.physics.errors import ModelInputError


def test_constant_capacity_includes_both_domain_endpoints() -> None:
    curve = ConstantCapacity(0.005, TemperatureRange(3.5, 4.5))

    assert evaluate_capacity_w(curve, 3.5) == 0.005
    assert evaluate_capacity_w(curve, 4.5) == 0.005


@pytest.mark.parametrize(
    "temperature_k",
    [math.nextafter(3.5, -math.inf), math.nextafter(4.5, math.inf)],
)
def test_constant_capacity_never_extrapolates(temperature_k: float) -> None:
    curve = ConstantCapacity(0.005, TemperatureRange(3.5, 4.5))

    with pytest.raises(ModelInputError) as exc_info:
        evaluate_capacity_w(curve, temperature_k)

    assert exc_info.value.code == "CAP_TEMPERATURE_OUT_OF_DOMAIN"


def test_pchip_reproduces_knots_and_stays_inside_adjacent_bounds() -> None:
    curve = TabulatedCapacity(
        (
            CapacityKnot(1.0, 0.0),
            CapacityKnot(2.0, 2.0),
            CapacityKnot(3.0, 1.0),
            CapacityKnot(4.0, 4.0),
        )
    )

    for knot in curve.knots:
        assert evaluate_capacity_w(curve, knot.temperature_k) == knot.capacity_w

    assert 1.0 <= evaluate_capacity_w(curve, 2.5) <= 2.0


def test_linear_pchip_case_has_expected_interior_value() -> None:
    curve = TabulatedCapacity(
        (
            CapacityKnot(1.0, 0.0),
            CapacityKnot(2.0, 1.0),
            CapacityKnot(3.0, 2.0),
        )
    )

    assert evaluate_capacity_w(curve, 1.5) == pytest.approx(0.5)


@pytest.mark.parametrize(
    "temperature_k",
    [math.nextafter(1.0, -math.inf), math.nextafter(3.0, math.inf)],
)
def test_tabulated_capacity_never_extrapolates(temperature_k: float) -> None:
    curve = TabulatedCapacity(
        (
            CapacityKnot(1.0, 0.0),
            CapacityKnot(2.0, 1.0),
            CapacityKnot(3.0, 2.0),
        )
    )

    with pytest.raises(ModelInputError) as exc_info:
        evaluate_capacity_w(curve, temperature_k)

    assert exc_info.value.code == "CAP_TEMPERATURE_OUT_OF_DOMAIN"


def test_invalid_capacity_table_is_rejected() -> None:
    curve = TabulatedCapacity(
        (
            CapacityKnot(2.0, 1.0),
            CapacityKnot(1.0, 2.0),
        )
    )

    with pytest.raises(ModelInputError) as exc_info:
        evaluate_capacity_w(curve, 1.5)

    assert exc_info.value.code == "CAP_TABLE_INVALID"


def test_finite_knots_with_overflowing_slopes_have_a_structured_failure() -> None:
    curve = TabulatedCapacity(
        (
            CapacityKnot(1.0, 1.0e308),
            CapacityKnot(2.0, 0.0),
            CapacityKnot(3.0, 1.0e308),
        )
    )

    with pytest.raises(ModelInputError) as exc_info:
        evaluate_capacity_w(curve, 2.5)

    assert exc_info.value.code == "CAP_RESULT_INVALID"
    assert exc_info.value.context["operation"] == "capacity_interpolation"
