from dataclasses import FrozenInstanceError
from math import copysign, fsum, inf, nextafter
from sys import float_info

import pytest
from tests.reproducibility_support import sealed_run
from tests.unit.analysis._stage_balance_helpers import capacity as _capacity
from tests.unit.analysis._stage_balance_helpers import evaluate as _evaluate
from tests.unit.analysis._stage_balance_helpers import local as _local
from tests.unit.analysis._stage_balance_helpers import path as _path
from tests.unit.analysis._stage_balance_helpers import scenario as _scenario
from tests.unit.analysis._stage_balance_helpers import selection as _selection

from cryoopt.analysis.stage_contributors import (
    StageContributorBreakdown,
    _breakdown,
    rank_stage_contributors,
)
from cryoopt.contracts.capacity import AccountingClass as ContractAccountingClass
from cryoopt.contracts.contributions import Contribution
from cryoopt.contracts.status import (
    CalculationStatus,
    ContributionStatus,
    RequirementClass,
)
from cryoopt.domain.records import AccountingClass, CapacityBasis
from cryoopt.io.run_json import analysis_run_json


def _rank(
    contributions: tuple[Contribution, ...], *, with_capacity: bool = True
) -> StageContributorBreakdown:
    selection = _selection(10.0) if with_capacity else None
    stage, _ = _evaluate(
        _scenario(selection),
        contributions,
        _capacity(selection) if selection is not None else None,
    )
    return _breakdown(stage, contributions)


def test_ranks_unrounded_inputs_with_stable_ties_and_separate_offsets() -> None:
    contributions = (
        _local("b-tie", 2.0),
        _path("outgoing", -5.0),
        _local("zero", 0.0),
        _local("a-tie", 2.0),
        _local("z-near", nextafter(2.0, inf)),
    )
    result = _rank(contributions)

    assert [row.contribution.owner_id for row in result.rows] == [
        "z-near",
        "a-tie",
        "b-tie",
        "outgoing",
        "zero",
    ]
    assert [row.incoming_rank for row in result.rows] == [1, 2, 3, None, None]
    assert [row.direction for row in result.rows] == [
        "incoming",
        "incoming",
        "incoming",
        "outgoing",
        "zero",
    ]
    assert result.rows[3].signed_heat_w == -5.0
    assert result.rows[4].signed_heat_w == 0.0
    assert result == _rank(tuple(reversed(contributions)))
    assert (
        fsum(row.signed_heat_w for row in result.rows if row.signed_heat_w is not None)
        == result.stage.signed_balance_w
    )


def test_intercept_keeps_same_cable_incoming_and_outgoing_segments() -> None:
    run = sealed_run(0)
    (result,) = rank_stage_contributors(run, "stage-4k")

    assert [row.contribution.contribution_id for row in result.rows] == [
        "intercept-cable-segment-002",
        "intercept-cable-segment-003",
    ]
    assert {row.contribution.owner_id for row in result.rows} == {"intercept-cable"}
    assert [row.direction for row in result.rows] == ["incoming", "outgoing"]
    assert [row.incoming_rank for row in result.rows] == [1, None]
    incoming, outgoing = (row.signed_heat_w for row in result.rows)
    assert incoming is not None and outgoing is not None
    assert incoming == result.stage.gross_heat_in_w
    assert -outgoing == result.stage.gross_heat_out_w
    assert fsum((incoming, outgoing)) == result.stage.signed_balance_w


def test_extreme_subnormal_and_signed_zero_terms_are_not_rescaled_or_rounded() -> None:
    tiny = nextafter(0.0, inf)
    largest = float_info.max
    result = _rank(
        (
            _path("small-out", -tiny),
            _path("large-out", -largest),
            _local("small-in", tiny),
            _local("large-in", largest),
            _local("negative-zero", -0.0),
        )
    )

    assert [row.contribution.owner_id for row in result.rows] == [
        "large-in",
        "small-in",
        "large-out",
        "small-out",
        "negative-zero",
    ]
    assert [row.signed_heat_w for row in result.rows] == [
        largest,
        tiny,
        -largest,
        -tiny,
        -0.0,
    ]
    assert [row.incoming_rank for row in result.rows] == [1, 2, None, None, None]
    zero = result.rows[-1]
    assert zero.direction == "zero" and zero.signed_heat_w is not None
    assert copysign(1.0, zero.signed_heat_w) == -1.0


def test_full_ledger_ranking_retains_capacity_baseline_terms_and_accounting() -> None:
    selection = _selection(
        10.0,
        CapacityBasis.INCREMENTAL_EXTERNAL_LOAD,
        (
            ("baseline", AccountingClass.INCLUDED_IN_SOURCE_BASELINE),
            ("incremental", AccountingClass.INCREMENTAL_EXTERNAL),
        ),
    )
    contributions = (
        _local(
            "baseline",
            5.0,
            accounting=ContractAccountingClass.INCLUDED_IN_SOURCE_BASELINE,
        ),
        _local(
            "incremental", 2.0, accounting=ContractAccountingClass.INCREMENTAL_EXTERNAL
        ),
    )
    stage, _ = _evaluate(_scenario(selection), contributions, _capacity(selection))
    result = _breakdown(stage, contributions)

    assert stage.signed_balance_w == 7.0 and stage.capacity_required_w == 2.0
    assert [row.contribution.owner_id for row in result.rows] == [
        "baseline",
        "incremental",
    ]
    assert result.rows[0].contribution is contributions[0]
    assert result.rows[0].incoming_rank == 1


def test_missing_required_inputs_remain_visible_and_unranked() -> None:
    invalid = _local("invalid", 0.0, status=ContributionStatus.INVALID)
    result = _rank((_local("known", 3.0), invalid))

    assert not result.required_contributions_complete
    assert result.stage.gross_heat_in_w is None
    assert result.stage.known_heat_in_subtotal_w == 3.0
    assert result.rows[0].incoming_rank == 1
    missing = result.rows[1]
    assert missing.contribution is invalid
    assert missing.direction == "unavailable"
    assert missing.signed_heat_w is None and missing.incoming_rank is None
    assert missing.contribution.diagnostic_codes == ("FIX_POWER_NONFINITE",)


def test_unavailable_passive_path_is_located_without_a_numeric_ledger() -> None:
    payload = _path("invalid-path", -1.0).model_dump()
    payload.update(
        status=ContributionStatus.INVALID,
        heat_current_w=None,
        ledger_entries=(),
        diagnostic_codes=("CND_NONFINITE_RESULT",),
    )
    contribution = Contribution.model_validate(payload)
    result = _rank((contribution,))

    assert not result.required_contributions_complete
    assert len(result.rows) == 1
    assert result.rows[0].contribution is contribution
    assert result.rows[0].direction == "unavailable"
    assert result.rows[0].signed_heat_w is None
    assert result.rows[0].incoming_rank is None


def test_unavailable_optional_input_does_not_claim_missing_required_heat() -> None:
    optional = _local(
        "optional",
        0.0,
        status=ContributionStatus.UNAVAILABLE_OPTIONAL,
        requirement=RequirementClass.OPTIONAL,
    )
    result = _rank((_local("known", 3.0), optional))

    assert result.required_contributions_complete
    assert result.rows[1].direction == "unavailable"
    assert result.rows[1].contribution is optional
    assert result.rows[1].signed_heat_w is None


def test_capacity_failure_does_not_suppress_known_heat_ranking() -> None:
    result = _rank((_local("known", 3.0),), with_capacity=False)

    assert result.stage.calculation_status is CalculationStatus.INCOMPLETE
    assert result.stage.capacity_w is None
    assert result.required_contributions_complete
    assert result.rows[0].incoming_rank == 1
    assert result.rows[0].signed_heat_w == 3.0


def test_overflowed_totals_do_not_discard_finite_individual_contributors() -> None:
    result = _rank((_local("a", 1e308), _local("b", 1e308)))

    assert result.stage.known_heat_in_subtotal_w is None
    assert result.stage.calculation_status is CalculationStatus.INCOMPLETE
    assert result.required_contributions_complete
    assert [row.signed_heat_w for row in result.rows] == [1e308, 1e308]
    assert [row.incoming_rank for row in result.rows] == [1, 2]


def test_empty_stage_is_explicit_without_an_invented_contribution() -> None:
    result = _rank((_local("elsewhere", 1.0, stage_id="another-stage"),))
    assert result.rows == ()
    assert result.required_contributions_complete


@pytest.mark.parametrize("stage_id", ("missing", "ambient"))
def test_only_existing_refrigerated_stages_can_be_selected(stage_id: str) -> None:
    with pytest.raises(ValueError, match="unknown refrigerated stage"):
        rank_stage_contributors(sealed_run(0), stage_id)


def test_projection_is_immutable_and_preserves_the_original_run() -> None:
    run = sealed_run(0)
    original = analysis_run_json(run)
    results = rank_stage_contributors(run)

    assert (
        tuple(item.stage.stage_id for item in results) == run.system_balance.stage_ids
    )
    assert results[0].stage is run.stage_balances[0]
    with pytest.raises(FrozenInstanceError):
        results[0].required_contributions_complete = False  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        results[0].rows[0].incoming_rank = 99  # type: ignore[misc]
    assert analysis_run_json(run) == original
