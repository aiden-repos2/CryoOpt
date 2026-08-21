import pytest

from cryoopt.application.study_device import evaluate_device_study
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.contracts.study_devices import (
    DeviceStudyRequest,
    IdentityTemperature,
    MeasuredTemperature,
    OffsetFloorTemperature,
    QubitEquilibriumRequest,
    ReadoutOccupationRequest,
)


def _q(value: float, unit: str) -> QuantityValue:
    return QuantityValue(value=value, unit=unit)


def test_device_study_keeps_qubit_and_readout_temperatures_independent() -> None:
    request = DeviceStudyRequest(
        qubit=QubitEquilibriumRequest(
            stage_id="mxc",
            frequency=_q(2.862, "GHz"),
            temperature=OffsetFloorTemperature(
                offset=_q(5.0, "mK"), floor=_q(30.0, "mK")
            ),
            max_excited_population=0.005,
        ),
        readout=ReadoutOccupationRequest(
            stage_id="mxc",
            frequency=_q(5.0, "GHz"),
            temperature=MeasuredTemperature(
                temperature=_q(40.0, "mK"), source_note="Measured on this setup."
            ),
            max_occupation=0.001,
        ),
    )

    result = evaluate_device_study(request, {"mxc": 0.020})

    assert result.outcome.state == "available"
    assert result.qubit_temperature_k == pytest.approx(0.030)
    assert result.readout_temperature_k == pytest.approx(0.040)
    assert result.qubit_budget_met is False
    assert result.readout_occupation is not None
    assert result.readout_limit_k is not None


def test_missing_stage_is_unavailable_while_other_device_values_remain() -> None:
    request = DeviceStudyRequest(
        qubit=QubitEquilibriumRequest(
            stage_id="absent",
            frequency=_q(5.0, "GHz"),
            temperature=IdentityTemperature(),
        ),
        readout=ReadoutOccupationRequest(
            stage_id="mxc",
            frequency=_q(5.0, "GHz"),
            temperature=IdentityTemperature(),
        ),
    )

    result = evaluate_device_study(request, {"mxc": 0.020})

    assert result.outcome.state == "unavailable"
    assert result.excited_population is None
    assert result.readout_occupation is not None
