from dataclasses import replace

import pytest
from tests.unit.diff_support import scenario

from cryoopt.analysis import (
    CableMetricId,
    DeltaStatus,
    DiffStatus,
    MetricDiff,
    MetricId,
    MetricScope,
    ScenarioDeltas,
    SourceValueStatus,
    compare_named_scenarios,
)
from cryoopt.contracts.cable_results import CableAssemblyResult, CableTradeResult
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import ApplicabilityStatus, CalculationStatus


def _cable(
    cable_id: str,
    *,
    scale: float = 1.0,
    missing_mass: bool = False,
) -> CableAssemblyResult:
    codes = ("CBL_OPTIONAL_MASS_UNAVAILABLE",) if missing_mass else ()
    return CableAssemblyResult(
        cable_id=cable_id,
        model_version="1.0.0",
        contribution_ids=(f"{cable_id}-segment-001",),
        calculation_status=CalculationStatus.COMPLETE,
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.UNREVIEWED,
        trade=CableTradeResult(
            mass_kg=None if missing_mass else 1.0 * scale,
            delay_s=2.0 * scale,
            attenuation_db=3.0 * scale,
            attenuation_basis="reference_condition_estimate",
            input_power_w=4.0 * scale,
            output_power_w=3.0 * scale,
            lost_power_w=1.0 * scale,
            diagnostic_codes=codes,
        ),
        diagnostic_codes=codes,
    )


def _cable_row(result: ScenarioDeltas, metric_id: CableMetricId) -> MetricDiff:
    return next(
        row
        for row in result.metrics
        if row.scope is MetricScope.CABLE and row.metric_id is metric_id
    )


def test_cable_trade_rows_have_explicit_scope_units_and_deltas() -> None:
    baseline = replace(scenario("baseline"), cable_results=(_cable("cable-a"),))
    candidate = replace(
        scenario("candidate"), cable_results=(_cable("cable-a", scale=2.0),)
    )

    result = compare_named_scenarios(
        (candidate, baseline), baseline_scenario_id="baseline"
    )

    assert result.status is DiffStatus.COMPLETE
    assert len(result.metrics) == len(MetricId) + len(CableMetricId)
    expected_units = {
        CableMetricId.MASS: "kg",
        CableMetricId.DELAY: "s",
        CableMetricId.ATTENUATION: "dB",
        CableMetricId.INPUT_POWER: "W",
        CableMetricId.OUTPUT_POWER: "W",
        CableMetricId.LOST_POWER: "W",
    }
    for metric_id, unit in expected_units.items():
        row = _cable_row(result, metric_id)
        assert row.stage_id is None
        assert row.cable_id == "cable-a"
        assert row.target_id == "cable-a"
        assert row.unit == unit
        candidate_cell = row.cells[1]
        baseline_value = row.cells[0].source_value
        assert baseline_value is not None
        assert candidate_cell.absolute_delta == pytest.approx(baseline_value)
        assert candidate_cell.relative_delta == pytest.approx(1.0)


def test_cable_union_is_canonical_and_retains_missing_cells() -> None:
    baseline = replace(
        scenario("baseline"),
        cable_results=(_cable("cable-b"), _cable("cable-a")),
    )
    candidate = replace(scenario("candidate"), cable_results=(_cable("cable-b"),))

    result = compare_named_scenarios(
        (baseline, candidate), baseline_scenario_id="baseline"
    )

    cable_targets = tuple(
        row.cable_id for row in result.metrics if row.scope is MetricScope.CABLE
    )
    assert cable_targets == (
        *("cable-a" for _ in CableMetricId),
        *("cable-b" for _ in CableMetricId),
    )
    missing = _cable_row(result, CableMetricId.MASS).cells[1]
    assert missing.source_value is None
    assert missing.source_status is SourceValueStatus.CABLE_MISSING
    assert missing.absolute_status is DeltaStatus.SOURCE_UNAVAILABLE
    assert result.status is DiffStatus.INCOMPLETE


def test_optional_metric_absence_does_not_invalidate_thermal_deltas() -> None:
    baseline = replace(scenario("baseline"), cable_results=(_cable("cable-a"),))
    candidate = replace(
        scenario("candidate", load_w=6.0),
        cable_results=(_cable("cable-a", missing_mass=True),),
    )

    result = compare_named_scenarios(
        (baseline, candidate), baseline_scenario_id="baseline"
    )

    mass = _cable_row(result, CableMetricId.MASS).cells[1]
    attenuation = _cable_row(result, CableMetricId.ATTENUATION).cells[1]
    stage = next(
        row
        for row in result.metrics
        if row.scope is MetricScope.STAGE and row.metric_id is MetricId.SIGNED_BALANCE
    ).cells[1]
    assert mass.source_status is SourceValueStatus.METRIC_UNAVAILABLE
    assert mass.absolute_status is DeltaStatus.SOURCE_UNAVAILABLE
    assert attenuation.absolute_status is DeltaStatus.AVAILABLE
    assert stage.absolute_delta == 2.0
    assert stage.absolute_status is DeltaStatus.AVAILABLE
    assert "COMPARISON_OUTCOME_INELIGIBLE" not in mass.diagnostic_codes
    assert result.status is DiffStatus.INCOMPLETE


def test_incomplete_cable_result_is_null_and_explicitly_ineligible() -> None:
    unavailable = CableAssemblyResult(
        cable_id="cable-a",
        model_version="1.0.0",
        contribution_ids=("cable-a-segment-001",),
        calculation_status=CalculationStatus.INCOMPLETE,
        applicability_status=ApplicabilityStatus.OUT_OF_DOMAIN,
        evidence_status=EvidenceStatus.UNREVIEWED,
        trade=None,
        diagnostic_codes=("CBL_COUNT_INVALID",),
    )
    baseline = replace(scenario("baseline"), cable_results=(_cable("cable-a"),))
    candidate = replace(scenario("candidate"), cable_results=(unavailable,))

    result = compare_named_scenarios(
        (baseline, candidate), baseline_scenario_id="baseline"
    )

    cell = _cable_row(result, CableMetricId.MASS).cells[1]
    assert cell.source_value is None
    assert cell.source_status is SourceValueStatus.CABLE_UNAVAILABLE
    assert cell.absolute_status is DeltaStatus.OUTCOME_INELIGIBLE
    assert result.status is DiffStatus.INCOMPLETE
