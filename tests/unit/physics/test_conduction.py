import math

import pytest

from cryoopt.domain.curves import (
    ConductivityKnot,
    ConstantConductivity,
    TabulatedConductivity,
    TemperatureRange,
)
from cryoopt.physics.conduction import conductive_heat_w
from cryoopt.physics.errors import ModelInputError


def _constant_curve() -> ConstantConductivity:
    return ConstantConductivity(0.1, TemperatureRange(4.0, 300.0))


def test_constant_conductivity_matches_analytical_limit() -> None:
    result = conductive_heat_w(300.0, 4.0, 1.0, 1.0e-4, 3, _constant_curve())

    assert result == pytest.approx(3 * 0.1 * 1.0e-4 * 296.0)


def test_endpoint_order_does_not_change_conductive_magnitude() -> None:
    forward = conductive_heat_w(300.0, 4.0, 1.0, 1.0e-4, 1, _constant_curve())
    reversed_result = conductive_heat_w(
        4.0, 300.0, 1.0, 1.0e-4, 1, _constant_curve()
    )

    assert reversed_result == forward
    assert conductive_heat_w(4.0, 4.0, 1.0, 1.0e-4, 1, _constant_curve()) == 0.0


def test_log_log_exponent_minus_one_has_exact_analytical_integral() -> None:
    curve = TabulatedConductivity(
        (
            ConductivityKnot(1.0, 2.0),
            ConductivityKnot(4.0, 0.5),
        )
    )

    result = conductive_heat_w(4.0, 1.0, 1.0, 1.0, 1, curve)

    assert result == pytest.approx(2.0 * math.log(4.0), rel=1.0e-14)


@pytest.mark.parametrize(
    ("hot_temperature_k", "cold_temperature_k"),
    [
        (math.nextafter(300.0, math.inf), 4.0),
        (300.0, math.nextafter(4.0, -math.inf)),
    ],
)
def test_conductivity_never_extrapolates(
    hot_temperature_k: float, cold_temperature_k: float
) -> None:
    with pytest.raises(ModelInputError) as exc_info:
        conductive_heat_w(
            hot_temperature_k,
            cold_temperature_k,
            1.0,
            1.0e-4,
            1,
            _constant_curve(),
        )

    assert exc_info.value.code == "CND_PROPERTY_OUT_OF_DOMAIN"


@pytest.mark.parametrize(
    ("length_m", "area_m2", "path_count"),
    [(0.0, 1.0, 1), (1.0, 0.0, 1), (1.0, 1.0, 0)],
)
def test_nonpositive_geometry_is_rejected(
    length_m: float, area_m2: float, path_count: int
) -> None:
    with pytest.raises(ModelInputError) as exc_info:
        conductive_heat_w(10.0, 5.0, length_m, area_m2, path_count, _constant_curve())

    assert exc_info.value.code == "CND_GEOMETRY_NONPOSITIVE"
