import pytest

from cryoopt.physics.device_temperature import (
    DeviceTemperatureMapping,
    device_temperature_k,
    stage_temperature_limit_k,
)
from cryoopt.physics.errors import ModelInputError


def test_qubit_and_readout_can_use_independent_mappings() -> None:
    qubit = DeviceTemperatureMapping("offset_floor", offset_k=0.005, floor_k=0.030)
    readout = DeviceTemperatureMapping("offset_floor", offset_k=0.001, floor_k=0.010)

    assert device_temperature_k(0.020, qubit) == 0.030
    assert device_temperature_k(0.020, readout) == pytest.approx(0.021)
    assert stage_temperature_limit_k(0.030, qubit) == pytest.approx(0.025)


def test_floor_equality_is_feasible_but_higher_floor_is_not() -> None:
    mapping = DeviceTemperatureMapping("offset_floor", offset_k=0.005, floor_k=0.030)

    assert stage_temperature_limit_k(0.030, mapping) == pytest.approx(0.025)
    assert stage_temperature_limit_k(0.029, mapping) is None


def test_identity_is_selected_explicitly() -> None:
    mapping = DeviceTemperatureMapping("identity")

    assert device_temperature_k(0.020, mapping) == 0.020
    assert stage_temperature_limit_k(0.030, mapping) == 0.030


def test_measured_temperature_supports_forward_evaluation_only() -> None:
    mapping = DeviceTemperatureMapping("measured", measured_k=0.040)

    assert device_temperature_k(0.020, mapping) == 0.040
    with pytest.raises(ModelInputError) as error:
        stage_temperature_limit_k(0.030, mapping)

    assert error.value.code == "DEVICE_MEASURED_NOT_INVERTIBLE"


def test_invalid_mapping_fields_are_rejected() -> None:
    mapping = DeviceTemperatureMapping("identity", offset_k=0.005)

    with pytest.raises(ModelInputError) as error:
        device_temperature_k(0.020, mapping)

    assert error.value.code == "DEVICE_MAPPING_INVALID"
