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
    assert result.rf_power is not None
    assert result.rf_power.input_power_w == pytest.approx(1.0e-3)
    assert result.diagnostic_codes == ()


def test_optional_metrics_can_be_unavailable_without_losing_thermal_results() -> None:
    cable = _cable(
        density_kg_m3=None,
        phase_velocity_m_s=None,
        attenuation_db_m=None,
    )
    cable = CableAssembly(
        cable_id=cable.cable_id,
        model_id=cable.model_id,
        model_version=cable.model_version,
        count=cable.count,
        construction=cable.construction,
        anchors=cable.anchors,
        electrical_metric=None,
        rf_trade_case=None,
        connector_notes=(),
        omissions=(),
        thermalization_assumptions=(),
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
