from dataclasses import replace

import pytest

from cryoopt.domain.cables import (
    CableAnchor,
    CableAssembly,
    CableConstituent,
    CableRecord,
    ElectricalMetric,
    RfTradeCase,
)
from cryoopt.domain.curves import ConstantConductivity, TemperatureRange
from cryoopt.domain.records import MaterialRecord
from cryoopt.physics.cables import evaluate_cable
from cryoopt.physics.conduction import conductive_heat_w
from cryoopt.physics.errors import ModelInputError


def _material(conductivity: float = 2.0) -> MaterialRecord:
    return MaterialRecord(
        record_id="test-material",
        record_version="1.0.0",
        source_conditions=("analytical test",),
        material_grade=None,
        curve=ConstantConductivity(
            conductivity,
            TemperatureRange(minimum_k=4.0, maximum_k=300.0),
        ),
    )


def _cable(
    *,
    density_kg_m3: float | None = 8000.0,
    phase_velocity_m_s: float | None = 2.0e8,
    velocity_factor: float | None = None,
    attenuation_db_m: float | None = 0.3,
) -> CableAssembly:
    record = CableRecord(
        record_id="test-cable",
        record_version="1.0.0",
        source_conditions=("analytical test",),
        constituents=(
            CableConstituent(
                constituent_id="conductor",
                multiplicity=2,
                cross_section_m2=1.0e-6,
                material=_material(),
                density_kg_m3=density_kg_m3,
            ),
        ),
        phase_velocity_m_s=phase_velocity_m_s,
        velocity_factor=velocity_factor,
        attenuation_db_m=attenuation_db_m,
        attenuation_reference_frequency_hz=(
            5.0e9 if attenuation_db_m is not None else None
        ),
        attenuation_reference_temperature_k=(
            4.0 if attenuation_db_m is not None else None
        ),
        attenuation_conditions=(
            ("5 GHz at 4 K",) if attenuation_db_m is not None else ()
        ),
    )
    return CableAssembly(
        cable_id="cable-1",
        model_id="SM-CBL-001",
        model_version="1.0.0",
        count=3,
        construction=record,
        anchors=(
            CableAnchor("ambient", 0.0),
            CableAnchor("stage-50k", 0.5),
            CableAnchor("stage-4k", 1.0),
        ),
        electrical_metric=ElectricalMetric(5.0e9, 4.0),
        rf_trade_case=RfTradeCase(5.0e9, 1.0e-3),
        connector_notes=(),
        omissions=(),
        thermalization_assumptions=("ideal anchors",),
    )


def test_cable_segments_intercepts_and_aggregate_metrics() -> None:
    result = evaluate_cable(
        _cable(), {"ambient": 300.0, "stage-50k": 50.0, "stage-4k": 4.0}
    )

    assert [segment.heat_current_w for segment in result.segments] == pytest.approx(
        [0.006, 0.001104]
    )
    assert result.mass_kg == pytest.approx(0.048)
    assert result.delay_s == pytest.approx(5.0e-9)
    assert result.attenuation_db == pytest.approx(0.3)
    assert result.attenuation_basis == "reference_condition_estimate"
    assert result.rf_power is not None
    assert result.rf_power.input_power_w == pytest.approx(1.0e-3)
    assert result.diagnostic_codes == ()


def test_single_homogeneous_cable_segment_matches_conduction_kernel() -> None:
    cable = _cable()
    constituent = replace(cable.construction.constituents[0], multiplicity=1)
    single_segment = replace(
        cable,
        count=1,
        construction=replace(cable.construction, constituents=(constituent,)),
        anchors=(cable.anchors[0], cable.anchors[-1]),
    )

    result = evaluate_cable(single_segment, {"ambient": 300.0, "stage-4k": 4.0})
    expected = conductive_heat_w(
        300.0,
        4.0,
        1.0,
        constituent.cross_section_m2,
        1,
        constituent.material.curve,
    )

    assert len(result.segments) == 1
    assert result.segments[0].heat_current_w == pytest.approx(expected)


def test_optional_metrics_can_be_unavailable_without_losing_thermal_results() -> None:
    cable = _cable(
        density_kg_m3=None,
        phase_velocity_m_s=None,
        attenuation_db_m=None,
    )
    result = evaluate_cable(
        cable, {"ambient": 300.0, "stage-50k": 50.0, "stage-4k": 4.0}
    )

    assert all(segment.heat_current_w > 0.0 for segment in result.segments)
    assert result.mass_kg is None
    assert result.delay_s is None
    assert result.attenuation_db is None
    assert set(result.diagnostic_codes) == {
        "CBL_OPTIONAL_MASS_UNAVAILABLE",
        "CBL_OPTIONAL_DELAY_UNAVAILABLE",
        "CBL_OPTIONAL_ATTENUATION_UNAVAILABLE",
    }


def test_velocity_factor_uses_the_pinned_speed_of_light() -> None:
    cable = _cable(phase_velocity_m_s=None, velocity_factor=0.5)
    result = evaluate_cable(
        cable, {"ambient": 300.0, "stage-50k": 50.0, "stage-4k": 4.0}
    )
    assert result.delay_s == pytest.approx(1.0 / (0.5 * 299_792_458))


def test_constituents_sum_and_cable_count_scales_heat_and_mass() -> None:
    cable = _cable()
    second = CableConstituent(
        constituent_id="shield",
        multiplicity=1,
        cross_section_m2=2.0e-6,
        material=_material(1.0),
        density_kg_m3=4000.0,
    )
    composite = replace(
        cable,
        construction=replace(
            cable.construction,
            constituents=(*cable.construction.constituents, second),
        ),
    )
    temperatures = {"ambient": 300.0, "stage-50k": 50.0, "stage-4k": 4.0}
    result = evaluate_cable(composite, temperatures)
    doubled = evaluate_cable(replace(composite, count=6), temperatures)

    assert result.segments[0].heat_current_w == pytest.approx(0.009)
    assert doubled.segments[0].heat_current_w == pytest.approx(
        2.0 * result.segments[0].heat_current_w
    )
    assert result.mass_kg is not None
    assert doubled.mass_kg == pytest.approx(2.0 * result.mass_kg)


def test_mismatched_attenuation_conditions_are_not_evaluated() -> None:
    cable = _cable()
    mismatched_record = replace(
        cable.construction, attenuation_reference_frequency_hz=6.0e9
    )
    result = evaluate_cable(
        replace(cable, construction=mismatched_record),
        {"ambient": 300.0, "stage-50k": 50.0, "stage-4k": 4.0},
    )

    assert result.attenuation_db is None
    assert result.attenuation_basis is None
    assert result.rf_power is None
    assert "CBL_PRODUCT_DATA_MISMATCH" in result.diagnostic_codes


def test_unknown_or_misordered_anchors_fail_visibly() -> None:
    with pytest.raises(ModelInputError, match="unknown cable anchor") as unknown:
        evaluate_cable(_cable(), {"ambient": 300.0})
    assert unknown.value.code == "CBL_ANCHOR_UNKNOWN"

    with pytest.raises(ModelInputError, match="temperatures decrease") as order:
        evaluate_cable(
            _cable(),
            {"ambient": 300.0, "stage-50k": 4.0, "stage-4k": 50.0},
        )
    assert order.value.code == "CBL_ANCHOR_ORDER_INVALID"


@pytest.mark.parametrize("metric", ["mass", "delay", "attenuation"])
def test_optional_metric_overflow_preserves_other_metrics_and_heat(metric: str) -> None:
    cable = _cable(
        density_kg_m3=1.0e308 if metric == "mass" else 8000.0,
        phase_velocity_m_s=1.0e-320 if metric == "delay" else 2.0e8,
        attenuation_db_m=1.0e308 if metric == "attenuation" else 0.3,
    )
    constituent = replace(cable.construction.constituents[0], cross_section_m2=1.0)
    cable = replace(
        cable,
        construction=replace(cable.construction, constituents=(constituent,)),
        anchors=(CableAnchor("warm", 0.0), CableAnchor("cold", 10.0)),
    )

    result = evaluate_cable(cable, {"warm": 300.0, "cold": 4.0})

    assert result.segments[0].heat_current_w == pytest.approx(355.2)
    assert (result.mass_kg is None) == (metric == "mass")
    assert (result.delay_s is None) == (metric == "delay")
    assert (result.attenuation_db is None) == (metric == "attenuation")
    assert (result.rf_power is None) == (metric == "attenuation")
    assert result.diagnostic_codes == (f"CBL_OPTIONAL_{metric.upper()}_UNAVAILABLE",)


def test_overflow_in_constituent_sum_has_a_structured_failure() -> None:
    cable = _cable()
    constituent = replace(
        cable.construction.constituents[0], cross_section_m2=2.0e304
    )
    duplicate = replace(constituent, constituent_id="shield")
    cable = replace(
        cable,
        construction=replace(cable.construction, constituents=(constituent, duplicate)),
    )
    with pytest.raises(ModelInputError) as exc_info:
        evaluate_cable(cable, {"ambient": 300.0, "stage-50k": 50.0, "stage-4k": 4.0})
    assert exc_info.value.code == "CBL_NONFINITE_RESULT"
