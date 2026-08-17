"""Find the temperature range that satisfies all limits on a stage."""

import math
from dataclasses import dataclass
from typing import Literal

from cryoopt.physics.errors import ModelInputError

ConstraintState = Literal["bounded", "satisfied", "violated", "unavailable", "disabled"]
EnvelopeStatus = Literal["feasible", "empty", "unavailable", "out_of_domain"]


@dataclass(frozen=True, slots=True)
class TemperatureConstraint:
    constraint_id: str
    state: ConstraintState
    minimum_k: float | None = None
    maximum_k: float | None = None
    point_check_met: bool | None = None


@dataclass(frozen=True, slots=True)
class TemperatureEnvelope:
    status: EnvelopeStatus
    applicability: Literal["applicable", "screening_only"]
    minimum_k: float | None
    maximum_k: float | None
    lower_binding_ids: tuple[str, ...]
    upper_binding_ids: tuple[str, ...]
    unavailable_ids: tuple[str, ...]
    violated_ids: tuple[str, ...]
    upper_branch_unbounded: bool
    constraints: tuple[TemperatureConstraint, ...]


def measured_device_constraint(
    constraint_id: str, measured_temperature_k: float, maximum_temperature_k: float
) -> TemperatureConstraint:
    """Represent a measured device check without inventing a stage-temperature bound."""
    _nonnegative(measured_temperature_k, "measured device temperature")
    _nonnegative(maximum_temperature_k, "device temperature limit")
    return TemperatureConstraint(
        constraint_id,
        "unavailable",
        point_check_met=measured_temperature_k <= maximum_temperature_k,
    )


def intersect_temperature_constraints(
    study_minimum_k: float,
    study_maximum_k: float,
    constraints: tuple[TemperatureConstraint, ...],
    *,
    applicability_domain_k: tuple[float, float] | None,
) -> TemperatureEnvelope:
    """Intersect hard limits; missing requested checks never become passing limits."""
    _positive(study_minimum_k, "study minimum")
    _positive(study_maximum_k, "study maximum")
    if study_minimum_k > study_maximum_k:
        raise ModelInputError("ENV_DOMAIN_INVALID", "study minimum exceeds maximum")
    _validate_constraints(constraints)
    applicable = applicability_domain_k is not None
    lower = study_minimum_k
    upper = study_maximum_k
    lower_ids = ["study_domain"]
    upper_ids = ["study_domain"]
    if applicability_domain_k is not None:
        model_lower, model_upper = applicability_domain_k
        _positive(model_lower, "applicability minimum")
        _positive(model_upper, "applicability maximum")
        if model_lower > model_upper:
            raise ModelInputError(
                "ENV_DOMAIN_INVALID", "applicability minimum exceeds maximum"
            )
        if model_lower > upper or model_upper < lower:
            return _outcome("out_of_domain", applicable, constraints)
        lower, lower_ids = _raise_lower(
            lower, lower_ids, model_lower, "applicability_domain"
        )
        upper, upper_ids = _lower_upper(
            upper, upper_ids, model_upper, "applicability_domain"
        )

    unavailable = tuple(
        c.constraint_id for c in constraints if c.state == "unavailable"
    )
    violated = tuple(c.constraint_id for c in constraints if c.state == "violated")
    unbounded = not any(
        c.state == "bounded" and c.maximum_k is not None for c in constraints
    )
    if violated:
        return _outcome(
            "empty", applicable, constraints, unavailable, violated, unbounded
        )
    for constraint in constraints:
        if constraint.state != "bounded":
            continue
        if constraint.minimum_k is not None:
            lower, lower_ids = _raise_lower(
                lower, lower_ids, constraint.minimum_k, constraint.constraint_id
            )
        if constraint.maximum_k is not None:
            upper, upper_ids = _lower_upper(
                upper, upper_ids, constraint.maximum_k, constraint.constraint_id
            )
    if lower > upper:
        return _outcome("empty", applicable, constraints, unavailable, (), unbounded)
    if unavailable:
        return _outcome(
            "unavailable", applicable, constraints, unavailable, (), unbounded
        )
    return TemperatureEnvelope(
        "feasible",
        "applicable" if applicable else "screening_only",
        lower,
        upper,
        tuple(lower_ids),
        tuple(upper_ids),
        (),
        (),
        unbounded,
        constraints,
    )


def _outcome(
    status: EnvelopeStatus,
    applicable: bool,
    constraints: tuple[TemperatureConstraint, ...],
    unavailable: tuple[str, ...] = (),
    violated: tuple[str, ...] = (),
    unbounded: bool = False,
) -> TemperatureEnvelope:
    return TemperatureEnvelope(
        status,
        "applicable" if applicable else "screening_only",
        None,
        None,
        (),
        (),
        unavailable,
        violated,
        unbounded,
        constraints,
    )


def _raise_lower(
    current: float, binding_ids: list[str], candidate: float, candidate_id: str
) -> tuple[float, list[str]]:
    if candidate > current:
        return candidate, [candidate_id]
    if candidate == current:
        return current, [*binding_ids, candidate_id]
    return current, binding_ids


def _lower_upper(
    current: float, binding_ids: list[str], candidate: float, candidate_id: str
) -> tuple[float, list[str]]:
    if candidate < current:
        return candidate, [candidate_id]
    if candidate == current:
        return current, [*binding_ids, candidate_id]
    return current, binding_ids


def _validate_constraints(constraints: tuple[TemperatureConstraint, ...]) -> None:
    seen: set[str] = set()
    for constraint in constraints:
        if not constraint.constraint_id or constraint.constraint_id in seen:
            raise ModelInputError(
                "ENV_CONSTRAINT_INVALID", "constraint IDs must be unique and nonempty"
            )
        seen.add(constraint.constraint_id)
        if constraint.state == "bounded":
            if constraint.minimum_k is constraint.maximum_k is None:
                raise ModelInputError(
                    "ENV_CONSTRAINT_INVALID", "bounded constraint needs a bound"
                )
            if constraint.minimum_k is not None:
                _nonnegative(constraint.minimum_k, "constraint minimum")
            if constraint.maximum_k is not None:
                _nonnegative(constraint.maximum_k, "constraint maximum")
            if (
                constraint.minimum_k is not None
                and constraint.maximum_k is not None
                and constraint.minimum_k > constraint.maximum_k
            ):
                raise ModelInputError(
                    "ENV_CONSTRAINT_INVALID", "constraint minimum exceeds maximum"
                )
        elif constraint.state in {"satisfied", "violated", "unavailable", "disabled"}:
            if constraint.minimum_k is not None or constraint.maximum_k is not None:
                raise ModelInputError(
                    "ENV_CONSTRAINT_INVALID", "unbounded state cannot carry bounds"
                )
        else:
            raise ModelInputError(
                "ENV_CONSTRAINT_INVALID", "constraint state is unknown"
            )


def _nonnegative(value: float, label: str) -> None:
    if not math.isfinite(value) or value < 0.0:
        raise ModelInputError(
            "ENV_CONSTRAINT_INVALID", f"{label} must be finite and nonnegative"
        )


def _positive(value: float, label: str) -> None:
    if not math.isfinite(value) or value <= 0.0:
        raise ModelInputError(
            "ENV_DOMAIN_INVALID", f"{label} must be finite and positive"
        )
