"""Combine the temperature limits requested for one stage."""

from collections.abc import Mapping
from typing import Literal

from cryoopt.analysis.envelope import (
    TemperatureConstraint,
    intersect_temperature_constraints,
    measured_device_constraint,
)
from cryoopt.application.study_envelope_results import (
    constraint_result as _constraint_result,
)
from cryoopt.application.study_envelope_results import (
    envelope_result as _result,
)
from cryoopt.application.study_flow import (
    model_applicability,
    reference_crossing_for_request_k,
    selected_heat_load_w,
)
from cryoopt.contracts.material_records import TemperatureDomain
from cryoopt.contracts.study_devices import (
    DeviceStudyRequest,
    IdentityTemperature,
    MeasuredTemperature,
    OffsetFloorTemperature,
    QubitEquilibriumRequest,
    ReadoutOccupationRequest,
)
from cryoopt.contracts.study_flow import CirculationRequest, EnvelopeRequest
from cryoopt.contracts.study_results import (
    CirculationStudyResult,
    DeviceStudyResult,
    EnvelopeStudyResult,
    PackageOutcome,
)
from cryoopt.physics.circulation import positive_enthalpy_stage_minimum_k
from cryoopt.physics.device_temperature import (
    DeviceTemperatureMapping,
    stage_temperature_limit_k,
)
from cryoopt.physics.errors import ModelInputError
from cryoopt.physics.quantum import (
    qubit_temperature_limit_k,
    readout_temperature_limit_k,
)


def evaluate_envelope_study(
    request: EnvelopeRequest,
    *,
    device_request: DeviceStudyRequest | None,
    circulation_request: CirculationRequest | None,
    stage_temperatures_k: Mapping[str, float],
    selected_stage_heat_w: float | None,
    device_result: DeviceStudyResult | None = None,
    circulation_result: CirculationStudyResult | None = None,
) -> EnvelopeStudyResult:
    """Intersect requested limits only when they describe one common stage."""
    stages = _linked_stages(request, device_request, circulation_request)
    applicability: Literal["applicable", "screening_only"] = (
        "applicable"
        if "circulation" in request.enabled_constraints
        and circulation_request is not None
        and circulation_request.model_applicability_domain is not None
        else "screening_only"
    )
    if len(stages) > 1:
        return _result(
            request,
            "unavailable",
            PackageOutcome(
                state="unavailable",
                reason="enabled constraints refer to different stages",
            ),
            applicability=applicability,
        )
    constraints: list[TemperatureConstraint] = []
    try:
        for enabled in request.enabled_constraints:
            if enabled == "qubit_population":
                qubit = device_request.qubit if device_request else None
                constraints.append(_qubit_constraint(qubit, device_result))
            elif enabled == "readout_occupation":
                readout = device_request.readout if device_request else None
                constraints.append(_readout_constraint(readout, device_result))
            else:
                constraints.append(
                    _flow_constraint(
                        circulation_request,
                        circulation_result,
                        selected_stage_heat_w,
                    )
                )
        circulation_enabled = "circulation" in request.enabled_constraints
        applicability_domain = (
            _domain_k(circulation_request.model_applicability_domain)
            if circulation_enabled
            and circulation_request is not None
            and circulation_request.model_applicability_domain is not None
            else None
        )
        envelope = intersect_temperature_constraints(
            *_domain_k(request.study_domain),
            tuple(constraints),
            applicability_domain_k=applicability_domain,
        )
    except ModelInputError as error:
        return _result(
            request,
            "unavailable",
            PackageOutcome(state="failed", reason=f"{error.code}: {error}"),
            applicability=applicability,
        )
    binding = tuple(
        dict.fromkeys(
            label
            for label in (*envelope.lower_binding_ids, *envelope.upper_binding_ids)
            if label not in {"study_domain", "applicability_domain"}
        )
    )
    stage_id = next(iter(stages), None)
    operating_k = stage_temperatures_k.get(stage_id) if stage_id else None
    rows = tuple(_constraint_result(item, binding, operating_k) for item in constraints)
    outcome_state: Literal["available", "unavailable", "out_of_domain"]
    if envelope.status in {"feasible", "empty"}:
        outcome_state = "available"
    elif envelope.status == "unavailable":
        outcome_state = "unavailable"
    else:
        outcome_state = "out_of_domain"
    outcome = PackageOutcome(
        state=outcome_state,
        reason=(
            "empty constraint intersection"
            if envelope.status == "empty"
            else "point-only or missing constraint cannot bound the stage interval"
            if envelope.status == "unavailable"
            else None
        ),
    )
    return _result(
        request,
        envelope.status,
        outcome,
        applicability=envelope.applicability,
        lower=envelope.minimum_k,
        upper=envelope.maximum_k,
        constraints=rows,
        binding=binding,
        upper_branch_unbounded=envelope.upper_branch_unbounded,
    )


def _flow_constraint(
    request: CirculationRequest | None,
    result: CirculationStudyResult | None,
    selected_stage_heat_w: float | None,
) -> TemperatureConstraint:
    if request is None or request.available_flow_limit is None:
        return TemperatureConstraint("circulation", "unavailable")
    heat_w = selected_heat_load_w(request, selected_stage_heat_w)
    if heat_w is None or (result is not None and result.outcome.state == "failed"):
        return TemperatureConstraint("circulation", "unavailable")
    limit_mol_s = request.available_flow_limit.to_si("mol/s")
    applicability = model_applicability(request)
    lower = reference_crossing_for_request_k(
        request, heat_w, limit_mol_s, applicability
    )
    if request.model_kind == "full_95_11":
        enthalpy_floor = positive_enthalpy_stage_minimum_k(
            request.inlet_temperature.to_si("K")
        )
        lower = max(lower or 0.0, enthalpy_floor)
    if lower is None:
        return TemperatureConstraint("circulation", "satisfied")
    return TemperatureConstraint("circulation", "bounded", minimum_k=lower)


def _qubit_constraint(
    request: QubitEquilibriumRequest | None, result: DeviceStudyResult | None
) -> TemperatureConstraint:
    if request is None or request.max_excited_population is None:
        return TemperatureConstraint("qubit_population", "unavailable")
    limit_k = (
        result.qubit_limit_k
        if result is not None and result.qubit_limit_k is not None
        else qubit_temperature_limit_k(
            request.frequency.to_si("Hz"), request.max_excited_population
        )
    )
    return _device_constraint("qubit_population", request.temperature, limit_k)


def _readout_constraint(
    request: ReadoutOccupationRequest | None, result: DeviceStudyResult | None
) -> TemperatureConstraint:
    if request is None or request.max_occupation is None:
        return TemperatureConstraint("readout_occupation", "unavailable")
    limit_k = (
        result.readout_limit_k
        if result is not None and result.readout_limit_k is not None
        else readout_temperature_limit_k(
            request.frequency.to_si("Hz"), request.max_occupation
        )
    )
    return _device_constraint("readout_occupation", request.temperature, limit_k)


def _device_constraint(
    constraint_id: str,
    choice: IdentityTemperature | OffsetFloorTemperature | MeasuredTemperature,
    limit_k: float,
) -> TemperatureConstraint:
    if isinstance(choice, MeasuredTemperature):
        return measured_device_constraint(
            constraint_id, choice.temperature.to_si("K"), limit_k
        )
    mapping = (
        DeviceTemperatureMapping("identity")
        if isinstance(choice, IdentityTemperature)
        else DeviceTemperatureMapping(
            "offset_floor", choice.offset.to_si("K"), choice.floor.to_si("K")
        )
    )
    stage_limit = stage_temperature_limit_k(limit_k, mapping)
    if stage_limit is None:
        return TemperatureConstraint(constraint_id, "violated")
    return TemperatureConstraint(constraint_id, "bounded", maximum_k=stage_limit)


def _linked_stages(
    request: EnvelopeRequest,
    device: DeviceStudyRequest | None,
    circulation: CirculationRequest | None,
) -> set[str]:
    stages: set[str] = set()
    if "qubit_population" in request.enabled_constraints and device and device.qubit:
        stages.add(device.qubit.stage_id)
    if (
        "readout_occupation" in request.enabled_constraints
        and device
        and device.readout
    ):
        stages.add(device.readout.stage_id)
    if "circulation" in request.enabled_constraints and circulation:
        stages.add(circulation.mxc_stage_id)
    return stages


def _domain_k(domain: TemperatureDomain) -> tuple[float, float]:
    return domain.minimum.to_si("K"), domain.maximum.to_si("K")
