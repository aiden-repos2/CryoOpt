import math

import pytest

from cryoopt.analysis.direct_loads import evaluate_direct_load
from cryoopt.contracts.status import ContributionStatus
from cryoopt.domain.sources import (
    DcI2RSource,
    DepositionFraction,
    FixedHeatSource,
    MeasuredRealPowerSource,
    OriginKind,
)
from cryoopt.domain.system import NodeRole, ThermalNode

ORIGIN = OriginKind.ENGINEERING_ASSUMPTION
NODES = {
    "stage-50k": ThermalNode("stage-50k", NodeRole.REFRIGERATED_STAGE, 50.0, None),
    "stage-4k": ThermalNode("stage-4k", NodeRole.REFRIGERATED_STAGE, 4.0, None),
}


def test_several_fixed_sources_retain_identity_and_exact_values() -> None:
    sources = (
        FixedHeatSource(
            "load-a", "SM-FIX-001", "1.0.0", "stage-4k", 1.0, "a", ORIGIN, "A"
        ),
        FixedHeatSource(
            "load-b", "SM-FIX-001", "1.0.0", "stage-4k", 2.0, "b", ORIGIN, "B"
        ),
    )
    contributions = tuple(
        evaluate_direct_load(source, NODES)[0][0] for source in sources
    )

    assert tuple(item.contribution_id for item in contributions) == (
        "load-a-fixed",
        "load-b-fixed",
    )
    assert math.fsum(item.heat_current_w or 0.0 for item in contributions) == 3.0


def test_electrical_deposition_conserves_power_across_stages() -> None:
    source = DcI2RSource(
        "drive",
        "SM-ELC-001",
        "1.0.0",
        (
            DepositionFraction("stage-50k", 0.75),
            DepositionFraction("stage-4k", 0.25),
        ),
        ORIGIN,
        "Synthetic drive.",
        2.0,
        3.0,
        0.5,
    )
    contributions, diagnostics = evaluate_direct_load(source, NODES)

    assert tuple(item.heat_current_w for item in contributions) == pytest.approx(
        (4.5, 1.5)
    )
    assert math.fsum(item.heat_current_w or 0.0 for item in contributions) == 6.0
    assert diagnostics == ()


def test_invalid_deposition_is_never_renormalized() -> None:
    source = DcI2RSource(
        "drive",
        "SM-ELC-001",
        "1.0.0",
        (
            DepositionFraction("stage-50k", 0.5),
            DepositionFraction("stage-4k", 0.4),
        ),
        ORIGIN,
        "Synthetic drive.",
        1.0,
        1.0,
        1.0,
    )
    contributions, diagnostics = evaluate_direct_load(source, NODES)

    assert all(item.status is ContributionStatus.INVALID for item in contributions)
    assert all(item.heat_current_w is None for item in contributions)
    assert diagnostics[0].code == "ELC_DEPOSITION_SUM_INVALID"


def test_measured_average_power_is_not_duty_scaled_again() -> None:
    source = MeasuredRealPowerSource(
        "measured",
        "SM-ELC-001",
        "1.0.0",
        (DepositionFraction("stage-4k", 1.0),),
        OriginKind.MEASURED,
        "Measured at the source.",
        0.125,
    )
    contributions, _ = evaluate_direct_load(source, NODES)
    assert contributions[0].heat_current_w == 0.125
    assert contributions[0].authored_source is not None
    assert contributions[0].authored_source.source_note == "Measured at the source."
