import math

from hypothesis import given, seed, settings
from hypothesis import strategies as st

from cryoopt.analysis.direct_loads import evaluate_direct_load
from cryoopt.domain.sources import DcViSource, DepositionFraction, OriginKind
from cryoopt.domain.system import NodeRole, ThermalNode
from cryoopt.physics.electrical import rf_power_metrics

PROPERTY_SETTINGS = settings(max_examples=64, deadline=None, database=None)
POSITIVE = st.floats(
    min_value=1.0e-6,
    max_value=100.0,
    allow_nan=False,
    allow_infinity=False,
)


@seed(2026080203)
@PROPERTY_SETTINGS
@given(
    voltage_v=POSITIVE,
    current_a=POSITIVE,
    duty_factor=st.floats(min_value=0.0, max_value=1.0),
    split_thousandths=st.integers(min_value=0, max_value=1000),
)
def test_electrical_deposition_conserves_source_power(
    voltage_v: float,
    current_a: float,
    duty_factor: float,
    split_thousandths: int,
) -> None:
    split = split_thousandths / 1000.0
    source = DcViSource(
        source_id="drive",
        model_id="SM-ELC-001",
        model_version="1.0.0",
        deposition=(
            DepositionFraction("stage-a", split),
            DepositionFraction("stage-b", 1.0 - split),
        ),
        origin_kind=OriginKind.ENGINEERING_ASSUMPTION,
        source_note="Property-test source.",
        voltage_v=voltage_v,
        current_a=current_a,
        duty_factor=duty_factor,
    )
    nodes = {
        "stage-a": ThermalNode(
            "stage-a", NodeRole.REFRIGERATED_STAGE, 50.0, None
        ),
        "stage-b": ThermalNode(
            "stage-b", NodeRole.REFRIGERATED_STAGE, 4.0, None
        ),
    }

    contributions, diagnostics = evaluate_direct_load(source, nodes)
    deposited_w = math.fsum(item.heat_current_w or 0.0 for item in contributions)

    assert diagnostics == ()
    assert math.isclose(
        deposited_w,
        duty_factor * voltage_v * current_a,
        rel_tol=2.0e-12,
        abs_tol=1.0e-18,
    )


@seed(2026080204)
@PROPERTY_SETTINGS
@given(
    attenuation_db=st.floats(min_value=0.0, max_value=200.0),
    input_power_w=st.floats(min_value=1.0e-15, max_value=1.0e3),
    power_scale=st.floats(min_value=0.1, max_value=10.0),
)
def test_rf_power_is_conserved_and_linear_in_input_power(
    attenuation_db: float,
    input_power_w: float,
    power_scale: float,
) -> None:
    base = rf_power_metrics(attenuation_db, input_power_w)
    scaled = rf_power_metrics(attenuation_db, input_power_w * power_scale)

    assert math.isclose(
        math.fsum((base.output_power_w, base.lost_power_w)),
        input_power_w,
        rel_tol=2.0e-12,
        abs_tol=1.0e-24,
    )
    assert math.isclose(
        scaled.output_power_w,
        base.output_power_w * power_scale,
        rel_tol=2.0e-12,
        abs_tol=1.0e-24,
    )
    assert math.isclose(
        scaled.lost_power_w,
        base.lost_power_w * power_scale,
        rel_tol=2.0e-12,
        abs_tol=1.0e-24,
    )
