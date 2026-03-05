"""Orthogonal scientific-result status vocabularies."""

from enum import StrEnum


class CalculationStatus(StrEnum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"


class ApplicabilityStatus(StrEnum):
    APPLICABLE = "applicable"
    SCREENING_ONLY = "screening_only"
    OUT_OF_DOMAIN = "out_of_domain"


class FeasibilityStatus(StrEnum):
    FEASIBLE = "feasible"
    INFEASIBLE = "infeasible"
    HEATING_REQUIRED = "heating_required"
    INDETERMINATE_ZERO_CAPACITY = "indeterminate_zero_capacity"
    UNAVAILABLE = "unavailable"


class ReserveStatus(StrEnum):
    NOT_CONFIGURED = "not_configured"
    MEETS_RESERVE = "meets_reserve"
    BELOW_RESERVE = "below_reserve"
    UNAVAILABLE = "unavailable"


class ContributionStatus(StrEnum):
    VALID = "valid"
    INVALID = "invalid"
    UNAVAILABLE_OPTIONAL = "unavailable_optional"


class RequirementClass(StrEnum):
    REQUIRED = "required"
    OPTIONAL = "optional"
