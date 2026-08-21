import pytest

from cryoopt.application.study_device import evaluate_device_study
from cryoopt.application.study_envelope import evaluate_envelope_study
from cryoopt.application.study_flow import evaluate_circulation_study
from cryoopt.contracts.material_records import TemperatureDomain
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.contracts.study_devices import (
    DeviceStudyRequest,
    IdentityTemperature,
    MeasuredTemperature,
    OffsetFloorTemperature,
    QubitEquilibriumRequest,
)
from cryoopt.contracts.study_flow import CirculationRequest, EnvelopeRequest


def _q(value: float, unit: str) -> QuantityValue:
    return QuantityValue(value=value, unit=unit)


def _domain() -> TemperatureDomain:
    return TemperatureDomain(minimum=_q(10.0, "mK"), maximum=_q(50.0, "mK"))


def _flow_request(**changes: object) -> CirculationRequest:
    values = dict(
        mxc_stage_id="mxc",
        model_kind="full_95_11",
        inlet_temperature=_q(10.0, "mK"),
        heat_load_source="specified_heat",
        heat_load_basis="total_heat",
        specified_heat=_q(36.9, "uW"),
        study_domain=_domain(),
        model_applicability_domain=_domain(),
        applicability_source_note="User-declared low-temperature model range.",
        reference_flow=_q(1.0, "mmol/s"),
        available_flow_limit=_q(0.8, "mmol/s"),
    )
    return CirculationRequest.model_validate({**values, **changes})


def test_circulation_reports_real_flow_limit_separately_from_reference() -> None:
    result = evaluate_circulation_study(
        _flow_request(), mxc_temperature_k=0.020, selected_stage_heat_w=None
    )

    assert result.outcome.state == "available"
    assert result.heat_load_w == pytest.approx(36.9e-6)
    assert result.required_flow_mol_s == pytest.approx(0.001)
    assert result.reference_flow_mol_s == pytest.approx(0.001)
    assert result.reference_crossing_k == pytest.approx(0.020)
    assert result.reference_crossing_status == "available"
    assert result.available_flow_limit_mol_s == pytest.approx(0.0008)
    assert result.flow_limit_met is False
    assert result.applicability == "applicable"


def test_reference_crossing_outside_sweep_preserves_valid_required_flow() -> None:
    request = _flow_request(
        study_domain=TemperatureDomain(minimum=_q(10.0, "mK"), maximum=_q(19.0, "mK")),
        available_flow_limit=_q(1.0, "mmol/s"),
    )

    result = evaluate_circulation_study(
        request, mxc_temperature_k=0.020, selected_stage_heat_w=None
    )

    assert result.outcome.state == "available"
    assert result.applicability == "applicable"
    assert result.required_flow_mol_s == pytest.approx(0.001)
    assert result.flow_limit_met is True
    assert result.reference_crossing_status == "out_of_domain"
    assert result.reference_crossing_k is None


def test_reference_crossing_outside_model_domain_preserves_valid_flow() -> None:
    request = _flow_request(
        model_applicability_domain=TemperatureDomain(
            minimum=_q(10.0, "mK"), maximum=_q(25.0, "mK")
        ),
        reference_flow=_q(0.5, "mmol/s"),
        available_flow_limit=_q(1.0, "mmol/s"),
    )

    result = evaluate_circulation_study(
        request, mxc_temperature_k=0.020, selected_stage_heat_w=None
    )

    assert result.outcome.state == "available"
    assert result.required_flow_mol_s == pytest.approx(0.001)
    assert result.flow_limit_met is True
    assert result.reference_crossing_status == "out_of_domain"
    assert result.reference_crossing_reason == (
        "reference crossing is outside model applicability"
    )
    assert result.reference_crossing_k is None


def test_selected_stage_total_cannot_be_reused_as_incremental_heat() -> None:
    request = _flow_request(
        heat_load_source="selected_stage_total",
        heat_load_basis="incremental_external",
        specified_heat=None,
    )

    result = evaluate_circulation_study(
        request, mxc_temperature_k=0.020, selected_stage_heat_w=36.9e-6
    )

    assert result.outcome.state == "unavailable"
    assert result.required_flow_mol_s is None


def test_flow_rejects_a_stage_temperature_outside_declared_domain() -> None:
    result = evaluate_circulation_study(
        _flow_request(), mxc_temperature_k=0.100, selected_stage_heat_w=None
    )

    assert result.outcome.state == "out_of_domain"
    assert result.required_flow_mol_s is None


def test_unsourced_model_domain_remains_screening_only() -> None:
    request = _flow_request(
        model_applicability_domain=None,
        applicability_source_note=None,
        reference_flow=None,
        available_flow_limit=_q(1.0, "mmol/s"),
    )
    flow_result = evaluate_circulation_study(
        request, mxc_temperature_k=0.020, selected_stage_heat_w=None
    )
    envelope_result = evaluate_envelope_study(
        EnvelopeRequest(study_domain=_domain(), enabled_constraints=("circulation",)),
        device_request=None,
        circulation_request=request,
        stage_temperatures_k={"mxc": 0.020},
        selected_stage_heat_w=None,
        circulation_result=flow_result,
    )

    assert flow_result.outcome.state == "available"
    assert flow_result.applicability == "screening_only"
    assert envelope_result.feasibility_status == "feasible"
    assert envelope_result.applicability == "screening_only"


def test_declared_model_domain_controls_flow_evaluation_not_plot_range() -> None:
    request = _flow_request(
        model_applicability_domain=TemperatureDomain(
            minimum=_q(10.0, "mK"), maximum=_q(15.0, "mK")
        )
    )

    result = evaluate_circulation_study(
        request, mxc_temperature_k=0.020, selected_stage_heat_w=None
    )

    assert result.outcome.state == "out_of_domain"
    assert result.applicability == "out_of_domain"
    assert result.required_flow_mol_s is None


def test_envelope_intersects_flow_and_offset_qubit_budget() -> None:
    device = DeviceStudyRequest(
        qubit=QubitEquilibriumRequest(
            stage_id="mxc",
            frequency=_q(2.862, "GHz"),
            temperature=OffsetFloorTemperature(
                offset=_q(5.0, "mK"), floor=_q(0.0, "mK")
            ),
            max_excited_population=0.005,
        )
    )
    flow = _flow_request(available_flow_limit=_q(1.0, "mmol/s"))
    device_result = evaluate_device_study(device, {"mxc": 0.020})
    flow_result = evaluate_circulation_study(
        flow, mxc_temperature_k=0.020, selected_stage_heat_w=None
    )

    result = evaluate_envelope_study(
        EnvelopeRequest(
            study_domain=_domain(),
            enabled_constraints=("circulation", "qubit_population"),
        ),
        device_request=device,
        circulation_request=flow,
        stage_temperatures_k={"mxc": 0.020},
        selected_stage_heat_w=None,
        device_result=device_result,
        circulation_result=flow_result,
    )

    assert result.feasibility_status == "feasible"
    assert result.applicability == "applicable"
    assert not result.upper_branch_unbounded
    assert result.feasible_lower_k == pytest.approx(0.020)
    assert result.feasible_upper_k == pytest.approx(0.02095, abs=0.00002)
    assert result.binding_constraint_ids == ("circulation", "qubit_population")
    assert all(row.limit_met_at_operating_point for row in result.constraints)


def test_measured_device_failure_is_a_point_check_without_stage_bound() -> None:
    device = DeviceStudyRequest(
        qubit=QubitEquilibriumRequest(
            stage_id="mxc",
            frequency=_q(2.862, "GHz"),
            temperature=MeasuredTemperature(
                temperature=_q(30.0, "mK"), source_note="Measured."
            ),
            max_excited_population=0.005,
        )
    )
    result = evaluate_envelope_study(
        EnvelopeRequest(
            study_domain=_domain(), enabled_constraints=("qubit_population",)
        ),
        device_request=device,
        circulation_request=None,
        stage_temperatures_k={"mxc": 0.020},
        selected_stage_heat_w=None,
    )

    assert result.feasibility_status == "unavailable"
    assert result.outcome.state == "unavailable"
    assert result.applicability == "screening_only"
    assert result.upper_branch_unbounded
    assert result.feasible_lower_k is result.feasible_upper_k is None
    assert result.constraints[0].upper_limit_k is None
    assert result.constraints[0].limit_met_at_operating_point is False


def test_requested_missing_budget_is_unavailable() -> None:
    device = DeviceStudyRequest(
        qubit=QubitEquilibriumRequest(
            stage_id="mxc",
            frequency=_q(5.0, "GHz"),
            temperature=IdentityTemperature(),
        )
    )
    result = evaluate_envelope_study(
        EnvelopeRequest(
            study_domain=_domain(), enabled_constraints=("qubit_population",)
        ),
        device_request=device,
        circulation_request=None,
        stage_temperatures_k={"mxc": 0.020},
        selected_stage_heat_w=None,
    )

    assert result.feasibility_status == "unavailable"
    assert result.constraints[0].outcome.state == "unavailable"


def test_zero_heat_still_excludes_non_cooling_fixed_inlet_temperatures() -> None:
    flow = _flow_request(
        specified_heat=_q(0.0, "W"),
        inlet_temperature=_q(100.0, "mK"),
        reference_flow=None,
        available_flow_limit=_q(1.0, "mmol/s"),
    )
    result = evaluate_envelope_study(
        EnvelopeRequest(study_domain=_domain(), enabled_constraints=("circulation",)),
        device_request=None,
        circulation_request=flow,
        stage_temperatures_k={"mxc": 0.020},
        selected_stage_heat_w=None,
    )

    assert result.feasibility_status == "feasible"
    assert result.feasible_lower_k is not None
    assert result.feasible_lower_k > 0.030
    assert result.constraints[0].limit_met_at_operating_point is False


def test_zero_heat_has_no_reference_crossing_but_flow_is_available() -> None:
    result = evaluate_circulation_study(
        _flow_request(specified_heat=_q(0.0, "W")),
        mxc_temperature_k=0.020,
        selected_stage_heat_w=None,
    )

    assert result.outcome.state == "available"
    assert result.required_flow_mol_s == 0.0
    assert result.reference_crossing_status == "zero_load"
    assert result.reference_crossing_k is None


def test_envelope_never_merges_limits_from_different_stages() -> None:
    device = DeviceStudyRequest(
        qubit=QubitEquilibriumRequest(
            stage_id="other-stage",
            frequency=_q(5.0, "GHz"),
            temperature=IdentityTemperature(),
            max_excited_population=0.005,
        )
    )
    result = evaluate_envelope_study(
        EnvelopeRequest(
            study_domain=_domain(),
            enabled_constraints=("qubit_population", "circulation"),
        ),
        device_request=device,
        circulation_request=_flow_request(),
        stage_temperatures_k={"mxc": 0.020, "other-stage": 0.025},
        selected_stage_heat_w=None,
    )

    assert result.feasibility_status == "unavailable"
    assert result.outcome.reason == "enabled constraints refer to different stages"
