import pytest
from tests.unit.analysis._stage_balance_helpers import capacity as _capacity
from tests.unit.analysis._stage_balance_helpers import evaluate as _evaluate
from tests.unit.analysis._stage_balance_helpers import local as _local
from tests.unit.analysis._stage_balance_helpers import path as _path
from tests.unit.analysis._stage_balance_helpers import scenario as _scenario
from tests.unit.analysis._stage_balance_helpers import selection as _selection

from cryoopt.analysis.stage_balances import evaluate_unranked_stage_balances
from cryoopt.analysis.thermal_budget import evaluate_components
from cryoopt.contracts.capacity import AccountingClass as ContractAccountingClass
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    ContributionStatus,
    FeasibilityStatus,
    RequirementClass,
    ReserveStatus,
)
from cryoopt.domain.records import AccountingClass, CapacityBasis
from cryoopt.normalization.inputs import normalize_project_inputs


def test_first_slice_matches_the_end_to_end_analytical_budget(
    reference_bytes: bytes,
) -> None:
    project = SystemProject.model_validate_json(reference_bytes)
    scenario = normalize_project_inputs(project).scenarios[0]

    balances, diagnostics = evaluate_unranked_stage_balances(
        scenario, evaluate_components(scenario)
    )

    stage = balances[0]
    assert stage.signed_balance_w == pytest.approx(0.004)
    assert stage.margin_w == pytest.approx(0.001)
    assert stage.utilization == pytest.approx(0.8)
    assert stage.reserve_fraction == pytest.approx(0.2)
    assert stage.reserve_status is ReserveStatus.MEETS_RESERVE
    assert stage.bottleneck_rank is None
    assert diagnostics == ()


def test_sources_and_signed_edges_form_the_complete_stage_ledger() -> None:
    selection = _selection(10.0)
    stage, _ = _evaluate(
        _scenario(selection),
        (_local("source", 2.0), _path("incoming", 5.0), _path("outgoing", -3.0)),
        _capacity(selection),
    )

    assert stage.known_heat_in_subtotal_w == 7.0
    assert stage.known_heat_out_subtotal_w == 3.0
    assert stage.signed_balance_w == 4.0
    assert stage.cooling_required_w == 4.0
    assert stage.margin_w == 6.0


def test_negative_margin_is_infeasible_but_reserve_is_independent() -> None:
    selection = _selection(10.0)
    stage, _ = _evaluate(
        _scenario(selection, threshold=0.1, overrides=(("stage-a", 0.25),)),
        (_local("load", 12.0),),
        _capacity(selection),
    )

    assert stage.margin_w == -2.0
    assert stage.utilization == 1.2
    assert stage.reserve_fraction == -0.2
    assert stage.feasibility_status is FeasibilityStatus.INFEASIBLE
    assert stage.reserve_threshold == 0.25
    assert stage.reserve_status is ReserveStatus.BELOW_RESERVE


def test_below_reserve_does_not_make_a_positive_margin_infeasible() -> None:
    selection = _selection(10.0)
    stage, _ = _evaluate(
        _scenario(selection, threshold=0.25),
        (_local("load", 8.0),),
        _capacity(selection),
    )

    assert stage.margin_w == 2.0
    assert stage.reserve_fraction == 0.2
    assert stage.reserve_status is ReserveStatus.BELOW_RESERVE
    assert stage.feasibility_status is FeasibilityStatus.FEASIBLE


def test_complete_negative_ledger_requires_heating_without_a_rating() -> None:
    selection = _selection(10.0)
    stage, diagnostics = _evaluate(
        _scenario(selection), (_path("outgoing", -2.0),), _capacity(selection)
    )

    assert stage.calculation_status is CalculationStatus.COMPLETE
    assert stage.heating_required_w == 2.0
    assert stage.capacity_balance_w == -2.0
    assert stage.capacity_required_w == 0.0
    assert stage.margin_w is None
    assert stage.feasibility_status is FeasibilityStatus.HEATING_REQUIRED
    assert stage.diagnostic_codes == ("HEATING_REQUIRED_FOR_SETPOINT",)
    assert diagnostics[0].code == "HEATING_REQUIRED_FOR_SETPOINT"


def test_missing_capacity_preserves_ledger_and_heating_notice() -> None:
    stage, diagnostics = _evaluate(
        _scenario(None),
        (_path("outgoing", -2.0),),
        None,
    )

    assert stage.signed_balance_w == -2.0
    assert stage.heating_required_w == 2.0
    assert stage.capacity_w is None
    assert stage.feasibility_status is FeasibilityStatus.UNAVAILABLE
    assert stage.diagnostic_codes == (
        "CAPACITY_REQUIRED_MISSING",
        "HEATING_REQUIRED_FOR_SETPOINT",
    )
    assert {item.code for item in diagnostics} == set(stage.diagnostic_codes)


def test_invalid_required_contribution_retains_only_known_subtotals() -> None:
    selection = _selection(10.0)
    stage, diagnostics = _evaluate(
        _scenario(selection),
        (
            _local("known-in", 5.0),
            _path("known-out", -2.0),
            _local("invalid", 0.0, status=ContributionStatus.INVALID),
        ),
        _capacity(selection),
    )

    assert stage.known_heat_in_subtotal_w == 5.0
    assert stage.known_heat_out_subtotal_w == 2.0
    assert stage.signed_balance_w is None
    assert stage.capacity_w == 10.0
    assert stage.calculation_status is CalculationStatus.INCOMPLETE
    assert stage.diagnostic_codes == ("FIX_POWER_NONFINITE",)
    assert diagnostics == ()


def test_incremental_capacity_uses_only_explicit_incremental_entries() -> None:
    selection = _selection(
        10.0,
        CapacityBasis.INCREMENTAL_EXTERNAL_LOAD,
        (
            ("baseline-incoming", AccountingClass.INCLUDED_IN_SOURCE_BASELINE),
            ("baseline-local", AccountingClass.INCLUDED_IN_SOURCE_BASELINE),
            ("external-local", AccountingClass.INCREMENTAL_EXTERNAL),
            ("external-outgoing", AccountingClass.INCREMENTAL_EXTERNAL),
        ),
    )
    contributions = (
        _local(
            "baseline-local",
            6.0,
            accounting=ContractAccountingClass.INCLUDED_IN_SOURCE_BASELINE,
        ),
        _path(
            "baseline-incoming",
            2.0,
            accounting=ContractAccountingClass.INCLUDED_IN_SOURCE_BASELINE,
        ),
        _local(
            "external-local",
            4.0,
            accounting=ContractAccountingClass.INCREMENTAL_EXTERNAL,
        ),
        _path(
            "external-outgoing",
            -1.0,
            accounting=ContractAccountingClass.INCREMENTAL_EXTERNAL,
        ),
    )
    stage, _ = _evaluate(_scenario(selection), contributions, _capacity(selection))

    assert stage.signed_balance_w == 11.0
    assert stage.capacity_balance_w == 3.0
    assert stage.capacity_required_w == 3.0
    assert stage.margin_w == 7.0
    assert stage.utilization == 0.3
    assert stage.reserve_fraction == 0.7


@pytest.mark.parametrize(
    "basis",
    [CapacityBasis.TOTAL_HEAT_LIFT, CapacityBasis.INCREMENTAL_EXTERNAL_LOAD],
)
def test_capacity_accounting_mismatch_invalidates_only_the_diff(
    basis: CapacityBasis,
) -> None:
    accounting = (
        (("load", AccountingClass.INCREMENTAL_EXTERNAL),)
        if basis is CapacityBasis.TOTAL_HEAT_LIFT
        else ()
    )
    selection = _selection(10.0, basis, accounting)
    stage, diagnostics = _evaluate(
        _scenario(selection), (_local("load", 4.0),), _capacity(selection)
    )

    assert stage.signed_balance_w == 4.0
    assert stage.capacity_balance_w is None
    assert stage.capacity_w == 10.0
    assert stage.diagnostic_codes == ("CAPACITY_ACCOUNTING_INVALID",)
    assert diagnostics[0].code == "CAPACITY_ACCOUNTING_INVALID"


def test_screening_capacity_retains_only_the_numeric_margin() -> None:
    selection = _selection(10.0, screening=True)
    stage, diagnostics = _evaluate(
        _scenario(selection), (_local("load", 4.0),), _capacity(selection)
    )

    assert stage.margin_w == 6.0
    assert stage.utilization is None
    assert stage.reserve_fraction is None
    assert stage.feasibility_status is FeasibilityStatus.UNAVAILABLE
    assert stage.applicability_status is ApplicabilityStatus.SCREENING_ONLY
    assert stage.diagnostic_codes == ("CAPACITY_SCREENING_ONLY",)
    assert diagnostics == ()


@pytest.mark.parametrize(
    ("load_w", "feasibility", "codes"),
    [
        (2.0, FeasibilityStatus.INFEASIBLE, ()),
        (
            0.0,
            FeasibilityStatus.INDETERMINATE_ZERO_CAPACITY,
            ("ZERO_CAPACITY_INDETERMINATE",),
        ),
    ],
)
def test_zero_capacity_truth_table(
    load_w: float,
    feasibility: FeasibilityStatus,
    codes: tuple[str, ...],
) -> None:
    selection = _selection(0.0)
    stage, _ = _evaluate(
        _scenario(selection), (_local("load", load_w),), _capacity(selection)
    )

    assert stage.margin_w == -load_w
    assert stage.utilization is None
    assert stage.reserve_fraction is None
    assert stage.feasibility_status is feasibility
    assert stage.diagnostic_codes == codes


def test_optional_unavailable_does_not_break_incremental_accounting() -> None:
    selection = _selection(
        10.0,
        CapacityBasis.INCREMENTAL_EXTERNAL_LOAD,
        (("valid", AccountingClass.INCREMENTAL_EXTERNAL),),
    )
    contributions = (
        _local("valid", 4.0, accounting=ContractAccountingClass.INCREMENTAL_EXTERNAL),
        _local(
            "optional",
            0.0,
            status=ContributionStatus.UNAVAILABLE_OPTIONAL,
            requirement=RequirementClass.OPTIONAL,
        ),
    )
    stage, _ = _evaluate(_scenario(selection), contributions, _capacity(selection))

    assert stage.capacity_required_w == 4.0
    assert stage.calculation_status is CalculationStatus.COMPLETE
    assert "CAPACITY_ACCOUNTING_INVALID" not in stage.diagnostic_codes


def test_finite_inputs_that_overflow_aggregation_are_typed_incomplete() -> None:
    selection = _selection(1.0e308)
    stage, diagnostics = _evaluate(
        _scenario(selection),
        (_local("load-a", 1.0e308), _local("load-b", 1.0e308)),
        _capacity(selection),
    )

    assert stage.known_heat_in_subtotal_w is None
    assert stage.known_heat_out_subtotal_w is None
    assert stage.calculation_status is CalculationStatus.INCOMPLETE
    assert stage.diagnostic_codes == ("BALANCE_NUMERIC_INVALID",)
    assert diagnostics[0].code == "BALANCE_NUMERIC_INVALID"


def test_ratio_overflow_retains_finite_ledger_and_diff() -> None:
    selection = _selection(5.0e-324)
    stage, diagnostics = _evaluate(
        _scenario(selection), (_local("load", 1.0e308),), _capacity(selection)
    )

    assert stage.signed_balance_w == 1.0e308
    assert stage.capacity_required_w == 1.0e308
    assert stage.margin_w is None
    assert stage.utilization is None
    assert stage.calculation_status is CalculationStatus.INCOMPLETE
    assert diagnostics[0].code == "BALANCE_NUMERIC_INVALID"
