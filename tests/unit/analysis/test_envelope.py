from cryoopt.analysis.envelope import (
    TemperatureConstraint,
    TemperatureEnvelope,
    intersect_temperature_constraints,
    measured_device_constraint,
)

DOMAIN = (0.010, 0.050)
APP = (0.015, 0.045)


def _intersect(*constraints: TemperatureConstraint) -> TemperatureEnvelope:
    return intersect_temperature_constraints(
        *DOMAIN, constraints, applicability_domain_k=APP
    )


def test_hard_intersection_keeps_each_constraint_and_binding_limit() -> None:
    constraints = (
        TemperatureConstraint("flow", "bounded", minimum_k=0.020),
        TemperatureConstraint("qubit", "bounded", maximum_k=0.030),
        TemperatureConstraint("readout", "bounded", maximum_k=0.040),
    )

    result = _intersect(*constraints)

    assert result.status == "feasible"
    assert (result.minimum_k, result.maximum_k) == (0.020, 0.030)
    assert result.lower_binding_ids == ("flow",)
    assert result.upper_binding_ids == ("qubit",)
    assert result.constraints == constraints
    assert not result.upper_branch_unbounded


def test_endpoint_equality_is_feasible_and_ties_are_preserved() -> None:
    result = _intersect(
        TemperatureConstraint("flow", "bounded", minimum_k=0.030),
        TemperatureConstraint("qubit", "bounded", maximum_k=0.030),
        TemperatureConstraint("readout", "bounded", maximum_k=0.030),
    )

    assert result.status == "feasible"
    assert result.minimum_k == result.maximum_k == 0.030
    assert result.upper_binding_ids == ("qubit", "readout")


def test_conflicting_hard_limits_empty_the_envelope() -> None:
    result = _intersect(
        TemperatureConstraint("flow", "bounded", minimum_k=0.040),
        TemperatureConstraint("qubit", "bounded", maximum_k=0.030),
    )

    assert result.status == "empty"
    assert result.minimum_k is result.maximum_k is None


def test_requested_unavailable_limit_does_not_silently_pass() -> None:
    result = _intersect(
        TemperatureConstraint("flow", "bounded", minimum_k=0.020),
        TemperatureConstraint("readout", "unavailable"),
        TemperatureConstraint("qubit", "disabled"),
    )

    assert result.status == "unavailable"
    assert result.unavailable_ids == ("readout",)
    assert result.minimum_k is result.maximum_k is None


def test_measured_device_check_does_not_create_stage_bound() -> None:
    passing = _intersect(measured_device_constraint("measured_qubit", 0.020, 0.030))
    failing = _intersect(measured_device_constraint("measured_qubit", 0.040, 0.030))

    assert passing.status == "unavailable"
    assert failing.status == "unavailable"
    assert passing.constraints[0].point_check_met is True
    assert failing.constraints[0].point_check_met is False


def test_nonoverlapping_model_domain_is_out_of_domain() -> None:
    result = intersect_temperature_constraints(
        *DOMAIN, (), applicability_domain_k=(0.100, 0.200)
    )

    assert result.status == "out_of_domain"


def test_missing_model_domain_is_explicitly_screening_only() -> None:
    result = intersect_temperature_constraints(*DOMAIN, (), applicability_domain_k=None)

    assert result.status == "feasible"
    assert result.applicability == "screening_only"
    assert result.upper_branch_unbounded


def test_a_known_violation_remains_empty_with_other_missing_checks() -> None:
    result = _intersect(
        TemperatureConstraint("qubit", "violated"),
        TemperatureConstraint("readout", "unavailable"),
    )

    assert result.status == "empty"
    assert result.violated_ids == ("qubit",)
    assert result.unavailable_ids == ("readout",)
