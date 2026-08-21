"""Turn one evaluated temperature interval into saved result records."""

from typing import Literal

from cryoopt.analysis.envelope import EnvelopeStatus, TemperatureConstraint
from cryoopt.contracts.study_flow import EnvelopeRequest
from cryoopt.contracts.study_results import (
    EnvelopeConstraintResult,
    EnvelopeStudyResult,
    PackageOutcome,
)


def constraint_result(
    constraint: TemperatureConstraint,
    binding: tuple[str, ...],
    operating_k: float | None,
) -> EnvelopeConstraintResult:
    met = None
    if constraint.point_check_met is not None:
        met = constraint.point_check_met
    elif constraint.state == "satisfied":
        met = True
    elif constraint.state == "violated":
        met = False
    elif constraint.state == "bounded" and operating_k is not None:
        met = (
            constraint.minimum_k is None or operating_k >= constraint.minimum_k
        ) and (constraint.maximum_k is None or operating_k <= constraint.maximum_k)
    return EnvelopeConstraintResult(
        constraint_id=constraint.constraint_id,
        outcome=PackageOutcome(
            state="unavailable" if constraint.state == "unavailable" else "available"
        ),
        lower_limit_k=constraint.minimum_k,
        upper_limit_k=constraint.maximum_k,
        limit_met_at_operating_point=met,
        binding=constraint.constraint_id in binding,
    )


def envelope_result(
    request: EnvelopeRequest,
    feasibility: EnvelopeStatus,
    outcome: PackageOutcome,
    *,
    applicability: Literal["applicable", "screening_only"],
    lower: float | None = None,
    upper: float | None = None,
    constraints: tuple[EnvelopeConstraintResult, ...] = (),
    binding: tuple[str, ...] = (),
    upper_branch_unbounded: bool = False,
) -> EnvelopeStudyResult:
    return EnvelopeStudyResult(
        outcome=outcome,
        feasibility_status=feasibility,
        applicability=applicability,
        model_id=request.model_id,
        model_version=request.model_version,
        study_lower_k=request.study_domain.minimum.to_si("K"),
        study_upper_k=request.study_domain.maximum.to_si("K"),
        feasible_lower_k=lower,
        feasible_upper_k=upper,
        constraints=constraints,
        binding_constraint_ids=binding,
        upper_branch_unbounded=upper_branch_unbounded,
    )
