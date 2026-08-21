"""Evaluate device temperatures and equilibrium conditions."""

from collections.abc import Mapping

from cryoopt.contracts.study_devices import (
    DeviceStudyRequest,
    IdentityTemperature,
    MeasuredTemperature,
    OffsetFloorTemperature,
)
from cryoopt.contracts.study_results import DeviceStudyResult, PackageOutcome
from cryoopt.physics.device_temperature import (
    DeviceTemperatureMapping,
    device_temperature_k,
)
from cryoopt.physics.errors import ModelInputError
from cryoopt.physics.quantum import (
    bose_occupation,
    excited_state_population,
    qubit_temperature_limit_k,
    readout_temperature_limit_k,
)


def evaluate_device_study(
    request: DeviceStudyRequest, stage_temperatures_k: Mapping[str, float]
) -> DeviceStudyResult:
    """Calculate available qubit/readout values without inferring device heating."""
    qubit_temperature_k = excited_population = qubit_limit_k = None
    readout_temperature_k = readout_occupation = readout_limit_k = None
    qubit_budget_met = readout_budget_met = None
    missing: list[str] = []
    try:
        if request.qubit is not None:
            qubit = request.qubit
            stage_k = stage_temperatures_k.get(qubit.stage_id)
            if stage_k is None:
                missing.append(f"qubit stage {qubit.stage_id}")
            else:
                device_k = device_temperature_k(stage_k, _mapping(qubit.temperature))
                frequency_hz = qubit.frequency.to_si("Hz")
                population = excited_state_population(frequency_hz, device_k)
                qubit_temperature_k = device_k
                excited_population = population
                if qubit.max_excited_population is not None:
                    qubit_limit_k = qubit_temperature_limit_k(
                        frequency_hz, qubit.max_excited_population
                    )
                    qubit_budget_met = population <= qubit.max_excited_population
        if request.readout is not None:
            readout = request.readout
            stage_k = stage_temperatures_k.get(readout.stage_id)
            if stage_k is None:
                missing.append(f"readout stage {readout.stage_id}")
            else:
                device_k = device_temperature_k(stage_k, _mapping(readout.temperature))
                frequency_hz = readout.frequency.to_si("Hz")
                occupation = bose_occupation(frequency_hz, device_k)
                readout_temperature_k = device_k
                readout_occupation = occupation
                if readout.max_occupation is not None:
                    readout_limit_k = readout_temperature_limit_k(
                        frequency_hz, readout.max_occupation
                    )
                    readout_budget_met = occupation <= readout.max_occupation
    except ModelInputError as error:
        return DeviceStudyResult(
            outcome=PackageOutcome(state="failed", reason=f"{error.code}: {error}"),
            model_id=request.model_id,
            model_version=request.model_version,
            qubit_frequency_hz=(
                request.qubit.frequency.to_si("Hz") if request.qubit else None
            ),
            readout_frequency_hz=(
                request.readout.frequency.to_si("Hz") if request.readout else None
            ),
            max_excited_population=(
                request.qubit.max_excited_population if request.qubit else None
            ),
            max_readout_occupation=(
                request.readout.max_occupation if request.readout else None
            ),
        )
    outcome = (
        PackageOutcome(state="unavailable", reason="missing " + ", ".join(missing))
        if missing
        else PackageOutcome(state="available")
    )
    return DeviceStudyResult(
        outcome=outcome,
        model_id=request.model_id,
        model_version=request.model_version,
        qubit_frequency_hz=(
            request.qubit.frequency.to_si("Hz") if request.qubit else None
        ),
        readout_frequency_hz=(
            request.readout.frequency.to_si("Hz") if request.readout else None
        ),
        max_excited_population=(
            request.qubit.max_excited_population if request.qubit else None
        ),
        max_readout_occupation=(
            request.readout.max_occupation if request.readout else None
        ),
        qubit_temperature_k=qubit_temperature_k,
        readout_temperature_k=readout_temperature_k,
        excited_population=excited_population,
        readout_occupation=readout_occupation,
        qubit_limit_k=qubit_limit_k,
        readout_limit_k=readout_limit_k,
        qubit_budget_met=qubit_budget_met,
        readout_budget_met=readout_budget_met,
    )


def _mapping(
    choice: IdentityTemperature | OffsetFloorTemperature | MeasuredTemperature,
) -> DeviceTemperatureMapping:
    if isinstance(choice, IdentityTemperature):
        return DeviceTemperatureMapping("identity")
    if isinstance(choice, OffsetFloorTemperature):
        return DeviceTemperatureMapping(
            "offset_floor",
            offset_k=choice.offset.to_si("K"),
            floor_k=choice.floor.to_si("K"),
        )
    return DeviceTemperatureMapping(
        "measured", measured_k=choice.temperature.to_si("K")
    )
