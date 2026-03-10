import math

from hypothesis import given, seed, settings
from hypothesis import strategies as st

from cryoopt.domain.curves import ConstantConductivity, TemperatureRange
from cryoopt.physics.conduction import conductive_heat_w
from cryoopt.physics.radiation import radiative_heat_w

PROPERTY_SETTINGS = settings(max_examples=64, deadline=None, database=None)


@seed(2026080201)
@PROPERTY_SETTINGS
@given(
    cold_k=st.floats(min_value=1.0, max_value=99.0),
    temperature_span_k=st.floats(min_value=1.0e-3, max_value=200.0),
    conductivity=st.floats(min_value=1.0e-4, max_value=1.0e3),
    length_m=st.floats(min_value=1.0e-3, max_value=10.0),
    area_m2=st.floats(min_value=1.0e-12, max_value=1.0e-4),
    path_count=st.integers(min_value=1, max_value=100),
    area_scale=st.floats(min_value=0.1, max_value=10.0),
    count_scale=st.integers(min_value=1, max_value=10),
)
def test_conduction_reversal_and_parallel_geometry_scaling(
    cold_k: float,
    temperature_span_k: float,
    conductivity: float,
    length_m: float,
    area_m2: float,
    path_count: int,
    area_scale: float,
    count_scale: int,
) -> None:
    hot_k = cold_k + temperature_span_k
    curve = ConstantConductivity(
        conductivity,
        TemperatureRange(minimum_k=0.5, maximum_k=350.0),
    )
    base = conductive_heat_w(
        hot_k, cold_k, length_m, area_m2, path_count, curve
    )
    reversed_endpoints = conductive_heat_w(
        cold_k, hot_k, length_m, area_m2, path_count, curve
    )
    area_scaled = conductive_heat_w(
        hot_k,
        cold_k,
        length_m,
        area_m2 * area_scale,
        path_count,
        curve,
    )
    count_scaled = conductive_heat_w(
        hot_k,
        cold_k,
        length_m,
        area_m2,
        path_count * count_scale,
        curve,
    )

    assert reversed_endpoints == base
    assert math.isclose(
        area_scaled,
        base * area_scale,
        rel_tol=2.0e-12,
        abs_tol=0.0,
    )
    assert math.isclose(
        count_scaled,
        base * count_scale,
        rel_tol=2.0e-12,
        abs_tol=0.0,
    )


@seed(2026080202)
@PROPERTY_SETTINGS
@given(
    temperature_a_k=st.floats(min_value=1.0, max_value=300.0),
    temperature_b_k=st.floats(min_value=1.0, max_value=300.0),
    area_a_m2=st.floats(min_value=1.0e-4, max_value=10.0),
    area_b_m2=st.floats(min_value=1.0e-4, max_value=10.0),
    coupling=st.floats(min_value=1.0e-3, max_value=1.0),
    emissivity_a=st.floats(min_value=0.02, max_value=1.0),
    emissivity_b=st.floats(min_value=0.02, max_value=1.0),
    area_scale=st.floats(min_value=0.1, max_value=10.0),
)
def test_radiation_reciprocity_and_compatible_area_scaling(
    temperature_a_k: float,
    temperature_b_k: float,
    area_a_m2: float,
    area_b_m2: float,
    coupling: float,
    emissivity_a: float,
    emissivity_b: float,
    area_scale: float,
) -> None:
    exchange_area_m2 = coupling * min(area_a_m2, area_b_m2)
    view_factor_a_to_b = exchange_area_m2 / area_a_m2
    view_factor_b_to_a = exchange_area_m2 / area_b_m2
    base = radiative_heat_w(
        temperature_a_k,
        temperature_b_k,
        area_a_m2,
        area_b_m2,
        emissivity_a,
        emissivity_b,
        view_factor_a_to_b,
    )
    swapped = radiative_heat_w(
        temperature_b_k,
        temperature_a_k,
        area_b_m2,
        area_a_m2,
        emissivity_b,
        emissivity_a,
        view_factor_b_to_a,
    )
    scaled = radiative_heat_w(
        temperature_a_k,
        temperature_b_k,
        area_a_m2 * area_scale,
        area_b_m2 * area_scale,
        emissivity_a,
        emissivity_b,
        view_factor_a_to_b,
    )

    assert math.isclose(swapped, base, rel_tol=2.0e-12, abs_tol=0.0)
    assert math.isclose(
        scaled,
        base * area_scale,
        rel_tol=2.0e-12,
        abs_tol=0.0,
    )
