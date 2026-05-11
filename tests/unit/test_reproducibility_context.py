from decimal import ROUND_DOWN, Inexact, Rounded, localcontext

import pytest
from tests.reproducibility_support import report_fixture

from cryoopt.contracts.reproducibility import ReproducibilityReport


@pytest.mark.parametrize("precision", [4, 80])
def test_report_contract_loads_independently_of_callers_decimal_context(
    precision: int,
) -> None:
    report = report_fixture()
    payload = report.model_dump_json()

    with localcontext() as caller_context:
        caller_context.prec = precision
        caller_context.rounding = ROUND_DOWN
        caller_context.traps[Inexact] = True
        caller_context.traps[Rounded] = True

        assert ReproducibilityReport.model_validate_json(payload, strict=True) == report
        assert caller_context.prec == precision
        assert caller_context.rounding == ROUND_DOWN
        assert caller_context.traps[Inexact]
        assert caller_context.traps[Rounded]
