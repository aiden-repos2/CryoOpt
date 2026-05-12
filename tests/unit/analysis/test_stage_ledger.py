import pytest
from tests.unit.analysis._stage_balance_helpers import capacity as _capacity
from tests.unit.analysis._stage_balance_helpers import evaluate as _evaluate
from tests.unit.analysis._stage_balance_helpers import local as _local
from tests.unit.analysis._stage_balance_helpers import path as _path
from tests.unit.analysis._stage_balance_helpers import scenario as _scenario
from tests.unit.analysis._stage_balance_helpers import selection as _selection

from cryoopt.contracts.status import FeasibilityStatus


@pytest.mark.parametrize("residual_w", [1.0e-17, -1.0e-17])
def test_cancellation_preserves_small_signed_load_and_rating(residual_w: float) -> None:
    selection = _selection(1.0e-18)
    residual = (
        _local("small-input", residual_w)
        if residual_w > 0.0
        else _path("small-output", residual_w)
    )
    stage, _ = _evaluate(
        _scenario(selection),
        (_path("incoming", 1.0), _path("outgoing", -1.0), residual),
        _capacity(selection),
    )

    assert stage.gross_heat_in_w == stage.gross_heat_out_w == 1.0
    assert stage.signed_balance_w == residual_w
    assert stage.cooling_required_w == max(residual_w, 0.0)
    assert stage.heating_required_w == max(-residual_w, 0.0)
    assert stage.feasibility_status is (
        FeasibilityStatus.INFEASIBLE
        if residual_w > 0.0
        else FeasibilityStatus.HEATING_REQUIRED
    )
