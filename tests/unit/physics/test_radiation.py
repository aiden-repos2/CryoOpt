import pytest

from cryoopt.constants import STEFAN_BOLTZMANN_W_M2_K4
from cryoopt.physics.errors import ModelInputError
from cryoopt.physics.radiation import radiative_heat_w


def test_black_surfaces_reduce_to_stefan_boltzmann_limit() -> None:
    result = radiative_heat_w(300.0, 4.0, 2.0, 2.0, 1.0, 1.0, 1.0)
    expected = STEFAN_BOLTZMANN_W_M2_K4 * 2.0 * (300.0**4 - 4.0**4)

    assert result == pytest.approx(expected, rel=1.0e-15)


def test_equal_temperature_radiation_is_exactly_zero() -> None:
    assert radiative_heat_w(4.0, 4.0, 2.0, 4.0, 0.1, 0.2, 1.0) == 0.0


def test_gray_surface_case_matches_independent_resistance_network() -> None:
    result = radiative_heat_w(300.0, 4.0, 2.0, 4.0, 0.1, 0.2, 1.0)
    resistance = 0.9 / (2.0 * 0.1) + 1.0 / 2.0 + 0.8 / (4.0 * 0.2)
    expected = STEFAN_BOLTZMANN_W_M2_K4 * (300.0**4 - 4.0**4) / resistance
    assert result == pytest.approx(expected, rel=1.0e-15)


def test_compatible_area_and_black_view_factor_scaling() -> None:
    base = radiative_heat_w(300.0, 4.0, 1.0, 1.0, 1.0, 1.0, 0.5)
    doubled_area = radiative_heat_w(300.0, 4.0, 2.0, 2.0, 1.0, 1.0, 0.5)
    doubled_view = radiative_heat_w(300.0, 4.0, 1.0, 1.0, 1.0, 1.0, 1.0)

    assert doubled_area == pytest.approx(2.0 * base)
    assert doubled_view == pytest.approx(2.0 * base)


def test_swapping_surfaces_with_reciprocal_factor_preserves_exchange() -> None:
    forward = radiative_heat_w(300.0, 4.0, 2.0, 4.0, 0.1, 0.2, 1.0)
    reversed_result = radiative_heat_w(4.0, 300.0, 4.0, 2.0, 0.2, 0.1, 0.5)

    assert reversed_result == pytest.approx(forward, rel=1.0e-15)


def test_invalid_reciprocal_view_factor_is_rejected() -> None:
    with pytest.raises(ModelInputError) as exc_info:
        radiative_heat_w(300.0, 4.0, 2.0, 1.0, 0.1, 0.2, 1.0)

    assert exc_info.value.code == "RAD_VIEW_FACTOR_OUT_OF_RANGE"


@pytest.mark.parametrize(
    ("emissivity_a", "area_a_m2", "expected_code"),
    [(0.0, 1.0, "RAD_EMISSIVITY_OUT_OF_RANGE"), (0.5, 0.0, "RAD_AREA_NONPOSITIVE")],
)
def test_invalid_radiation_domain_is_rejected(
    emissivity_a: float, area_a_m2: float, expected_code: str
) -> None:
    with pytest.raises(ModelInputError) as exc_info:
        radiative_heat_w(300.0, 4.0, area_a_m2, 1.0, emissivity_a, 0.5, 1.0)

    assert exc_info.value.code == expected_code


@pytest.mark.parametrize(
    ("temperature_a_k", "area_a_m2", "emissivity_a"),
    [(1.0e100, 1.0, 1.0), (300.0, 1.0e-320, 1.0e-320)],
)
def test_finite_inputs_cannot_produce_nonfinite_radiation(
    temperature_a_k: float, area_a_m2: float, emissivity_a: float
) -> None:
    with pytest.raises(ModelInputError) as exc_info:
        radiative_heat_w(
            temperature_a_k,
            4.0,
            area_a_m2,
            area_a_m2,
            emissivity_a,
            emissivity_a,
            1.0,
        )

    assert exc_info.value.code == "RAD_NONFINITE_RESULT"
    assert exc_info.value.context["operation"] == "radiative_heat_w"
