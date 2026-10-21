"""Operating cases and costs in a version 2 scenario diff."""

from typing import Literal

from pydantic import Field, FiniteFloat, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.diff import (
    ReportOutcomeReference,
    ScenarioDiff,
)
from cryoopt.contracts.identifiers import Identifier
from cryoopt.contracts.study_requests import OperatingCase
from cryoopt.contracts.study_results import CostStudyResult, OperatingCaseResult

CaseStatus = Literal[
    "comparable",
    "outcome_unavailable",
    "missing_baseline_case",
    "missing_case",
    "workload_mismatch",
    "requirements_mismatch",
    "result_unavailable",
]
CostStatus = Literal[
    "comparable",
    "outcome_unavailable",
    "case_incomparable",
    "capability_unmet",
    "capability_unknown",
    "missing_baseline_cost",
    "missing_cost",
    "result_unavailable",
    "currency_mismatch",
    "price_year_mismatch",
    "horizon_mismatch",
]
CapitalStatus = Literal[
    "comparable",
    "missing_baseline_cost",
    "missing_cost",
    "capital_unavailable",
    "currency_mismatch",
    "price_year_mismatch",
]


class OperatingCaseDiff(FrozenContract):
    scenario_id: Identifier
    installation_id: Identifier | None = None
    operating_configuration_id: Identifier | None = None
    operating_state_id: Identifier | None = None
    case: OperatingCase | None = None
    result: OperatingCaseResult | None = None
    status: CaseStatus
    same_configuration: bool | None = None
    smallest_margin_delta_w: FiniteFloat | None = None


class CostDiff(FrozenContract):
    scenario_id: Identifier
    result: CostStudyResult | None = None
    status: CostStatus
    ownership_delta: FiniteFloat | None = None
    capital_status: CapitalStatus | None = None
    capital_delta: FiniteFloat | None = None


class ScenarioDiffV2(ScenarioDiff):
    comparison_schema_version: Literal[2] = Field(default=2, title="Schema version")  # type: ignore[assignment]
    operating_cases: tuple[OperatingCaseDiff, ...]
    costs: tuple[CostDiff, ...]

    @model_validator(mode="after")
    def validate_phase3_rows(self) -> "ScenarioDiffV2":
        return self.validate_study_rows()

    def validate_study_rows(self) -> "ScenarioDiffV2":
        ids = tuple(item.scenario_id for item in self.scenario_outcomes)
        if tuple(item.scenario_id for item in self.operating_cases) != ids:
            raise ValueError("operating cases must match ordered scenario outcomes")
        if tuple(item.scenario_id for item in self.costs) != ids:
            raise ValueError("costs must match ordered scenario outcomes")
        baseline_case = next(
            row
            for row in self.operating_cases
            if row.scenario_id == self.baseline_scenario_id
        )
        baseline_cost = next(
            row for row in self.costs if row.scenario_id == self.baseline_scenario_id
        )
        outcomes = {item.scenario_id: item for item in self.scenario_outcomes}
        cases = {item.scenario_id: item for item in self.operating_cases}
        for case_row in self.operating_cases:
            if case_row.result is not None and case_row.case is None:
                raise ValueError("operating-case result requires a case request")
            if (
                case_row.result is not None
                and case_row.case is not None
                and case_row.result.case_id != case_row.case.case_id
            ):
                raise ValueError("operating-case result does not match its request")
            unavailable = isinstance(
                outcomes[case_row.scenario_id], ReportOutcomeReference
            )
            if case_row.status != case_status(baseline_case, case_row, unavailable):
                raise ValueError("operating case status is inconsistent")
            if case_row.same_configuration != configuration_match(
                baseline_case, case_row
            ):
                raise ValueError("operating-case configuration check is inconsistent")
            expected_margin = (
                case_row.result.smallest_stage_margin_w
                - baseline_case.result.smallest_stage_margin_w
                if case_row.status == "comparable"
                and case_row.result is not None
                and baseline_case.result is not None
                and case_row.result.smallest_stage_margin_w is not None
                and baseline_case.result.smallest_stage_margin_w is not None
                else None
            )
            if case_row.smallest_margin_delta_w != expected_margin:
                raise ValueError("smallest-margin delta is inconsistent")
        for cost_row in self.costs:
            unavailable = isinstance(
                outcomes[cost_row.scenario_id], ReportOutcomeReference
            )
            expected = cost_status(
                baseline_cost,
                cost_row,
                baseline_case,
                cases[cost_row.scenario_id],
                unavailable,
            )
            if cost_row.status != expected:
                raise ValueError("cost difference status is inconsistent")
            expected_delta = (
                cost_row.result.ownership_total - baseline_cost.result.ownership_total
                if expected == "comparable"
                and cost_row.result is not None
                and baseline_cost.result is not None
                and cost_row.result.ownership_total is not None
                and baseline_cost.result.ownership_total is not None
                else None
            )
            if cost_row.ownership_delta != expected_delta:
                raise ValueError("ownership-cost delta is inconsistent")
            _validate_capital_diff(baseline_cost, cost_row)
        return self


def case_status(
    baseline: OperatingCaseDiff,
    candidate: OperatingCaseDiff,
    unavailable: bool,
) -> CaseStatus:
    if unavailable:
        return "outcome_unavailable"
    if baseline.case is None:
        return "missing_baseline_case"
    if candidate.case is None:
        return "missing_case"
    if candidate.case.workload_id != baseline.case.workload_id:
        return "workload_mismatch"
    if _requirements(candidate.case) != _requirements(baseline.case):
        return "requirements_mismatch"
    if baseline.result is None or candidate.result is None:
        return "result_unavailable"
    if (
        "reserve" in candidate.case.required_study_constraints
        and candidate.result.required_reserve_thresholds
        != baseline.result.required_reserve_thresholds
    ):
        return "requirements_mismatch"
    return "comparable"


def configuration_match(
    baseline: OperatingCaseDiff, candidate: OperatingCaseDiff
) -> bool | None:
    baseline_ids = (
        baseline.installation_id,
        baseline.operating_configuration_id,
        baseline.operating_state_id,
    )
    candidate_ids = (
        candidate.installation_id,
        candidate.operating_configuration_id,
        candidate.operating_state_id,
    )
    return (
        baseline_ids == candidate_ids if all((*baseline_ids, *candidate_ids)) else None
    )


def cost_status(
    baseline: CostDiff,
    candidate: CostDiff,
    baseline_case: OperatingCaseDiff,
    candidate_case: OperatingCaseDiff,
    unavailable: bool,
) -> CostStatus:
    if unavailable:
        return "outcome_unavailable"
    if candidate_case.status != "comparable":
        return "case_incomparable"
    if baseline_case.case is not None and not any(
        (
            baseline_case.case.required_channels,
            baseline_case.case.required_stage_ids,
            baseline_case.case.required_study_constraints,
        )
    ):
        return "capability_unknown"
    if baseline_case.case is not None and baseline_case.case.required_for_design:
        assert baseline_case.result is not None and candidate_case.result is not None
        checks = (
            baseline_case.result.overall_requirements_met,
            candidate_case.result.overall_requirements_met,
        )
        if False in checks:
            return "capability_unmet"
        if None in checks:
            return "capability_unknown"
    if baseline.result is None:
        return "missing_baseline_cost"
    if candidate.result is None:
        return "missing_cost"
    if (
        baseline.result.outcome.state != "available"
        or candidate.result.outcome.state != "available"
        or baseline.result.ownership_total is None
        or candidate.result.ownership_total is None
    ):
        return "result_unavailable"
    diffs: tuple[tuple[str, CostStatus], ...] = (
        ("currency", "currency_mismatch"),
        ("price_year", "price_year_mismatch"),
        ("horizon_years", "horizon_mismatch"),
    )
    for field, label in diffs:
        if getattr(baseline.result, field) != getattr(candidate.result, field):
            return label
    return "comparable"


def _requirements(case: OperatingCase) -> tuple[object, ...]:
    return (
        case.required_for_design,
        tuple(
            sorted((item.channel_kind, item.count) for item in case.required_channels)
        ),
        tuple(sorted(case.required_stage_ids)),
        tuple(sorted(case.required_study_constraints)),
    )


def capital_status(baseline: CostDiff, candidate: CostDiff) -> CapitalStatus:
    """Compare supplied prices independently of annual costs and capability."""
    if baseline.result is None:
        return "missing_baseline_cost"
    if candidate.result is None:
        return "missing_cost"
    if baseline.result.capital_total is None or candidate.result.capital_total is None:
        return "capital_unavailable"
    if baseline.result.currency != candidate.result.currency:
        return "currency_mismatch"
    if baseline.result.price_year != candidate.result.price_year:
        return "price_year_mismatch"
    return "comparable"


def _validate_capital_diff(baseline: CostDiff, candidate: CostDiff) -> None:
    # Older files omit the purchase price difference.
    if candidate.capital_status is None:
        if candidate.capital_delta is not None:
            raise ValueError("capital-cost delta requires a recorded status")
        return
    expected = capital_status(baseline, candidate)
    if candidate.capital_status != expected:
        raise ValueError("purchase price status is inconsistent")
    delta = (
        candidate.result.capital_total - baseline.result.capital_total
        if expected == "comparable"
        and candidate.result is not None
        and baseline.result is not None
        and candidate.result.capital_total is not None
        and baseline.result.capital_total is not None
        else None
    )
    if candidate.capital_delta != delta:
        raise ValueError("capital-cost delta is inconsistent")
