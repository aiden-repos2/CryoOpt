import pytest

from cryoopt.physics.circulation import (
    CirculationApplicability,
    cooling_power_w,
    positive_enthalpy_stage_minimum_k,
    reduced_cooling_power_w,
    reference_flow_crossing_k,
    required_circulation_mol_s,
    required_reduced_circulation_mol_s,
)
from cryoopt.physics.errors import ModelInputError

DOMAIN = CirculationApplicability("bounded", 0.010, 0.100)


def test_enthalpy_model_and_both_reference_crossings_agree() -> None:
    heat_w = cooling_power_w(0.001, 0.020, 0.010, DOMAIN)

    assert heat_w == pytest.approx(36.9e-6)
    assert required_circulation_mol_s(heat_w, 0.020, 0.010, DOMAIN) == pytest.approx(
        0.001
    )
    assert reference_flow_crossing_k(
        heat_w, 0.001, DOMAIN, inlet_ratio=0.5
    ) == pytest.approx(0.020)
    assert reference_flow_crossing_k(
        heat_w, 0.001, DOMAIN, fixed_inlet_temperature_k=0.010
    ) == pytest.approx(0.020)


def test_reduced_beta_model_is_separate_and_invertible() -> None:
    heat_w = reduced_cooling_power_w(0.001, 0.020, 47.30, DOMAIN)

    assert heat_w == pytest.approx(18.92e-6)
    assert required_reduced_circulation_mol_s(
        heat_w, 0.020, 47.30, DOMAIN
    ) == pytest.approx(0.001)


def test_zero_load_has_no_reference_flow_crossing() -> None:
    assert reference_flow_crossing_k(0.0, 0.001, DOMAIN, inlet_ratio=0.5) is None


def test_fixed_inlet_has_a_positive_enthalpy_floor_even_with_zero_heat_load() -> None:
    minimum_k = positive_enthalpy_stage_minimum_k(0.100)

    assert minimum_k > 0.100 * (11.0 / 95.0) ** 0.5
    screening = CirculationApplicability("screening_only")
    assert cooling_power_w(0.001, minimum_k, 0.100, screening) > 0.0


def test_nonpositive_enthalpy_and_undeclared_model_domain_fail() -> None:
    with pytest.raises(ModelInputError) as error:
        required_circulation_mol_s(1e-6, 0.020, 0.100, DOMAIN)
    assert error.value.code == "FLOW_NONCOOLING"

    with pytest.raises(ModelInputError) as error:
        cooling_power_w(0.001, 0.020, 0.010, CirculationApplicability("bounded"))
    assert error.value.code == "FLOW_DOMAIN_INVALID"


def test_explicit_screening_mode_is_distinct_from_a_bounded_model() -> None:
    screening = CirculationApplicability("screening_only")

    assert cooling_power_w(0.001, 0.020, 0.010, screening) == pytest.approx(36.9e-6)
    with pytest.raises(ModelInputError) as error:
        cooling_power_w(0.001, 0.200, 0.010, DOMAIN)
    assert error.value.code == "FLOW_OUT_OF_DOMAIN"


def test_singular_inlet_ratio_is_not_a_cooling_design() -> None:
    with pytest.raises(ModelInputError) as error:
        reference_flow_crossing_k(1e-6, 0.001, DOMAIN, inlet_ratio=3.0)

    assert error.value.code == "FLOW_NONCOOLING"
