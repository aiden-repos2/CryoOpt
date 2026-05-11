from decimal import Decimal, Inexact, Rounded, localcontext

import pytest
from tests.integration.test_catalog_resolution import _catalog_case
from tests.reproducibility_support import sealed_run, tolerance_policy

from cryoopt.analysis.reproducibility import compare_run_reproducibility
from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.reproducibility import (
    ObservationStatus,
    QuantityKind,
    ReproducibilityStatus,
)
from cryoopt.contracts.run import AnalysisRun, EngineIdentity
from cryoopt.contracts.status import ReserveStatus
from cryoopt.io.run_integrity import seal_analysis_run

MASS_PATH = "/cable_results/intercept-cable/trade/mass_kg"


def test_equal_scientific_results_are_exact_across_execution_contexts() -> None:
    baseline = sealed_run(0)
    candidate = sealed_run(1)

    result = compare_run_reproducibility(baseline, candidate, tolerance_policy())

    assert baseline.checksum != candidate.checksum
    assert result.status is ReproducibilityStatus.EXACT
    assert result.compatibility_mismatches == ()
    assert result.nonnumeric_mismatches == ()
    assert result.observations
    assert all(item.status is ObservationStatus.EXACT for item in result.observations)


@pytest.mark.parametrize("keep_some_snapshots", (False, True))
def test_optional_catalog_payloads_do_not_change_scientific_compatibility(
    reference_bytes: bytes, keep_some_snapshots: bool
) -> None:
    data, registry = _catalog_case(reference_bytes)
    current = analyze_project_bytes(data, catalog_registry=registry)
    assert isinstance(current, AnalysisRun)
    entries = tuple(
        entry
        if keep_some_snapshots and index
        else entry.model_copy(update={"record_snapshot": None})
        for index, entry in enumerate(current.catalog_snapshot)
    )
    legacy = seal_analysis_run(current.model_copy(update={"catalog_snapshot": entries}))

    result = compare_run_reproducibility(legacy, current, tolerance_policy())

    assert legacy.checksum != current.checksum
    assert legacy.result_fingerprint == current.result_fingerprint
    assert result.status is ReproducibilityStatus.EXACT
    assert result.compatibility_mismatches == ()


def test_quantity_specific_rules_cover_every_supported_kind() -> None:
    baseline = _with_trade_metrics(
        sealed_run(0),
        attenuation_db=1.0,
        attenuation_basis="reference_condition_estimate",
        input_power_w=3e-6,
        output_power_w=2e-6,
        lost_power_w=1e-6,
    )
    baseline = _with_reserve_threshold(baseline, 0.1)
    baseline_mass = _mass(baseline)
    baseline_delay = _delay(baseline)
    candidate = _with_trade_metrics(
        sealed_run(1),
        mass_kg=baseline_mass + 5e-7,
        delay_s=baseline_delay + 5e-13,
        attenuation_db=1.0 + 5e-7,
        attenuation_basis="reference_condition_estimate",
        input_power_w=3.5e-6,
        output_power_w=2.4e-6,
        lost_power_w=1.1e-6,
    )
    candidate = _with_reserve_threshold(candidate, 0.1 + 5e-7)
    policy = tolerance_policy(
        power=(1e-6, 1e-9),
        mass=(1e-6, 1e-9),
        duration=(1e-12, 1e-9),
        attenuation=(1e-6, 1e-9),
        dimensionless=(1e-6, 1e-9),
    )

    result = compare_run_reproducibility(baseline, candidate, policy)
    changed = tuple(
        item
        for item in result.observations
        if item.status is ObservationStatus.WITHIN_TOLERANCE
    )

    assert result.status is ReproducibilityStatus.WITHIN_TOLERANCE
    assert {item.quantity_kind for item in changed} == set(QuantityKind)
    mass = next(item for item in changed if item.path == MASS_PATH)
    baseline_decimal = Decimal.from_float(mass.baseline_value)
    candidate_decimal = Decimal.from_float(mass.candidate_value)
    expected_limit = Decimal.from_float(policy.mass.absolute_tolerance) + (
        Decimal.from_float(policy.mass.relative_tolerance)
        * max(abs(baseline_decimal), abs(candidate_decimal))
    )
    assert Decimal(mass.absolute_error_decimal) == abs(
        baseline_decimal - candidate_decimal
    )
    assert Decimal(mass.tolerance_limit_decimal) == expected_limit


def test_numerical_difference_beyond_its_rule_is_outside_tolerance() -> None:
    baseline = sealed_run(0)
    candidate = _with_trade_metrics(sealed_run(1), mass_kg=_mass(baseline) + 2e-6)

    result = compare_run_reproducibility(
        baseline,
        candidate,
        tolerance_policy(mass=(1e-6, 0.0)),
    )
    mass = next(item for item in result.observations if item.path == MASS_PATH)

    assert result.status is ReproducibilityStatus.OUTSIDE_TOLERANCE
    assert mass.status is ObservationStatus.OUTSIDE_TOLERANCE
    assert result.nonnumeric_mismatches == ()


@pytest.mark.parametrize("precision", (4, 80))
def test_diff_is_independent_of_ambient_decimal_context(precision: int) -> None:
    baseline = sealed_run(0)
    candidate = _with_trade_metrics(sealed_run(1), mass_kg=_mass(baseline) + 5e-7)
    policy = tolerance_policy(mass=(1e-6, 1e-9))
    expected = compare_run_reproducibility(baseline, candidate, policy)

    with localcontext() as context:
        context.prec = precision
        context.traps[Inexact] = True
        context.traps[Rounded] = True
        context.clear_flags()

        actual = compare_run_reproducibility(baseline, candidate, policy)

        assert actual == expected
        assert context.prec == precision
        assert context.traps[Inexact] and context.traps[Rounded]
        assert not any(context.flags.values())


def test_categorical_and_missing_values_are_explicit_mismatches() -> None:
    baseline = sealed_run(0)
    categorical = sealed_run(1)
    cable = categorical.cable_results[0].model_copy(
        update={"evidence_status": EvidenceStatus.UNREVIEWED}
    )
    categorical = seal_analysis_run(
        categorical.model_copy(update={"cable_results": (cable,)})
    )

    categorical_result = compare_run_reproducibility(
        baseline, categorical, tolerance_policy()
    )
    categorical_mismatch = next(
        item
        for item in categorical_result.nonnumeric_mismatches
        if item.path == "/cable_results/intercept-cable/evidence_status"
    )

    assert categorical_result.status is ReproducibilityStatus.OUTSIDE_TOLERANCE
    assert categorical_mismatch.baseline_value_json == '"not_assessed"'
    assert categorical_mismatch.candidate_value_json == '"unreviewed"'

    missing = _with_trade_metrics(sealed_run(1), mass_kg=None)
    missing_result = compare_run_reproducibility(baseline, missing, tolerance_policy())
    missing_mismatch = next(
        item for item in missing_result.nonnumeric_mismatches if item.path == MASS_PATH
    )

    assert missing_result.status is ReproducibilityStatus.OUTSIDE_TOLERANCE
    assert missing_mismatch.baseline_value_json != "null"
    assert missing_mismatch.candidate_value_json == "null"
    assert all(item.path != MASS_PATH for item in missing_result.observations)


def test_changed_engine_version_is_incompatible() -> None:
    baseline = sealed_run(0)
    candidate = sealed_run(1)
    candidate = seal_analysis_run(
        candidate.model_copy(
            update={
                "engine": EngineIdentity(
                    package_version="9.9.9", build_id=candidate.engine.build_id
                )
            }
        )
    )

    result = compare_run_reproducibility(baseline, candidate, tolerance_policy())

    assert result.status is ReproducibilityStatus.INCOMPATIBLE
    assert tuple(item.path for item in result.compatibility_mismatches) == (
        "/engine/package_version",
    )
    assert result.observations == ()
    assert result.nonnumeric_mismatches == ()


def _with_trade_metrics(run: AnalysisRun, **changes: object) -> AnalysisRun:
    cable = run.cable_results[0]
    assert cable.trade is not None
    trade = cable.trade.model_copy(update=changes)
    updated = cable.model_copy(update={"trade": trade})
    return seal_analysis_run(run.model_copy(update={"cable_results": (updated,)}))


def _with_reserve_threshold(run: AnalysisRun, value: float) -> AnalysisRun:
    stage = run.stage_balances[0].model_copy(
        update={
            "reserve_threshold": value,
            "reserve_status": ReserveStatus.MEETS_RESERVE,
        }
    )
    stages = (stage, *run.stage_balances[1:])
    return seal_analysis_run(run.model_copy(update={"stage_balances": stages}))


def _mass(run: AnalysisRun) -> float:
    trade = run.cable_results[0].trade
    assert trade is not None and trade.mass_kg is not None
    return trade.mass_kg


def _delay(run: AnalysisRun) -> float:
    trade = run.cable_results[0].trade
    assert trade is not None and trade.delay_s is not None
    return trade.delay_s
