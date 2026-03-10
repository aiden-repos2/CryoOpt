import math

from hypothesis import given, seed, settings
from hypothesis import strategies as st

from cryoopt.domain.cables import (
    CableAnchor,
    CableAssembly,
    CableConstituent,
    CableRecord,
)
from cryoopt.domain.curves import ConstantConductivity, TemperatureRange
from cryoopt.domain.records import MaterialRecord
from cryoopt.physics.cables import evaluate_cable

PROPERTY_SETTINGS = settings(max_examples=64, deadline=None, database=None)


def _cable(
    count: int,
    conductivity_w_m_k: float,
    area_m2: float,
    density_kg_m3: float,
    multiplicity: int,
    segment_a_m: float,
    segment_b_m: float,
) -> CableAssembly:
    material = MaterialRecord(
        record_id="property-material",
        record_version="1.0.0",
        source_conditions=("property test",),
        material_grade=None,
        curve=ConstantConductivity(
            conductivity_w_m_k,
            TemperatureRange(minimum_k=0.5, maximum_k=400.0),
        ),
    )
    construction = CableRecord(
        record_id="property-cable",
        record_version="1.0.0",
        source_conditions=("property test",),
        constituents=(
            CableConstituent(
                constituent_id="conductor",
                multiplicity=multiplicity,
                cross_section_m2=area_m2,
                material=material,
                density_kg_m3=density_kg_m3,
            ),
        ),
        phase_velocity_m_s=None,
        velocity_factor=None,
        attenuation_db_m=None,
        attenuation_reference_frequency_hz=None,
        attenuation_reference_temperature_k=None,
        attenuation_conditions=(),
    )
    return CableAssembly(
        cable_id="property-cable",
        model_id="SM-CBL-001",
        model_version="1.0.0",
        count=count,
        construction=construction,
        anchors=(
            CableAnchor("warm", 0.0),
            CableAnchor("intercept", segment_a_m),
            CableAnchor("cold", segment_a_m + segment_b_m),
        ),
        electrical_metric=None,
        rf_trade_case=None,
        connector_notes=(),
        omissions=(),
        thermalization_assumptions=("ideal anchors",),
    )


@seed(2026080205)
@PROPERTY_SETTINGS
@given(
    count=st.integers(min_value=1, max_value=50),
    count_scale=st.integers(min_value=1, max_value=10),
    conductivity=st.floats(min_value=1.0e-4, max_value=100.0),
    area_m2=st.floats(min_value=1.0e-12, max_value=1.0e-4),
    density_kg_m3=st.floats(min_value=1.0, max_value=2.0e4),
    multiplicity=st.integers(min_value=1, max_value=8),
    segment_a_m=st.floats(min_value=1.0e-3, max_value=5.0),
    segment_b_m=st.floats(min_value=1.0e-3, max_value=5.0),
    cold_k=st.floats(min_value=1.0, max_value=50.0),
    cold_span_k=st.floats(min_value=1.0e-3, max_value=100.0),
    warm_span_k=st.floats(min_value=1.0e-3, max_value=200.0),
)
def test_cable_count_scales_each_segment_and_total_mass(
    count: int,
    count_scale: int,
    conductivity: float,
    area_m2: float,
    density_kg_m3: float,
    multiplicity: int,
    segment_a_m: float,
    segment_b_m: float,
    cold_k: float,
    cold_span_k: float,
    warm_span_k: float,
) -> None:
    intercept_k = cold_k + cold_span_k
    warm_k = intercept_k + warm_span_k
    cable = _cable(
        count,
        conductivity,
        area_m2,
        density_kg_m3,
        multiplicity,
        segment_a_m,
        segment_b_m,
    )
    scaled_cable = _cable(
        count * count_scale,
        conductivity,
        area_m2,
        density_kg_m3,
        multiplicity,
        segment_a_m,
        segment_b_m,
    )
    temperatures = {"warm": warm_k, "intercept": intercept_k, "cold": cold_k}

    base = evaluate_cable(cable, temperatures)
    scaled = evaluate_cable(scaled_cable, temperatures)

    assert len(scaled.segments) == len(base.segments)
    segment_pairs = zip(base.segments, scaled.segments, strict=True)
    for base_segment, scaled_segment in segment_pairs:
        assert math.isclose(
            scaled_segment.heat_current_w,
            base_segment.heat_current_w * count_scale,
            rel_tol=2.0e-12,
            abs_tol=0.0,
        )
    assert base.mass_kg is not None
    assert scaled.mass_kg is not None
    assert math.isclose(
        scaled.mass_kg,
        base.mass_kg * count_scale,
        rel_tol=2.0e-12,
        abs_tol=0.0,
    )
