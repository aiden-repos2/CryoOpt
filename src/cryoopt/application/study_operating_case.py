"""Check a declared operating case against its selected run results."""

from cryoopt.contracts.balances import StageBalance
from cryoopt.contracts.project_v2 import ScenarioV2
from cryoopt.contracts.status import FeasibilityStatus, ReserveStatus
from cryoopt.contracts.study_results import OperatingCaseResult, StudyResults


def _all_known_checks(checks: tuple[bool | None, ...]) -> bool | None:
    if False in checks:
        return False
    if None in checks:
        return None
    return True


def evaluate_operating_case(
    scenario: ScenarioV2,
    balances: tuple[StageBalance, ...],
    studies: StudyResults,
) -> OperatingCaseResult | None:
    case = scenario.operating_case
    if case is None:
        return None
    cables = {item.cable_id: item for item in scenario.system.cable_assemblies}
    required = {item.channel_kind: item.count for item in case.required_channels}
    available = {
        item.channel_kind: sum(
            cables[cable_id].count for cable_id in item.cable_assembly_ids
        )
        for item in case.required_channels
        if item.cable_assembly_ids
    }
    channels_met = (
        all(available[key] >= count for key, count in required.items())
        if len(available) == len(required)
        else None
    )

    stages = {item.stage_id: item for item in balances}
    selected = tuple(stages[stage_id] for stage_id in case.required_stage_ids)
    thermal_checks = tuple(
        True
        if item.feasibility_status is FeasibilityStatus.FEASIBLE
        else None
        if item.feasibility_status
        in (
            FeasibilityStatus.UNAVAILABLE,
            FeasibilityStatus.INDETERMINATE_ZERO_CAPACITY,
        )
        else False
        for item in selected
    )
    thermal_met = _all_known_checks(thermal_checks)
    margins = tuple(item.margin_w for item in selected if item.margin_w is not None)
    study_checks: dict[str, bool | None] = {
        name: (
            studies.device.qubit_budget_met
            if name == "qubit_population" and studies.device is not None
            else studies.device.readout_budget_met
            if name == "readout_occupation" and studies.device is not None
            else studies.circulation.flow_limit_met
            if name == "circulation"
            and studies.circulation is not None
            and studies.circulation.outcome.state == "available"
            and studies.circulation.applicability == "applicable"
            else None
        )
        for name in case.required_study_constraints
    }
    reserve_thresholds = None
    if "reserve" in case.required_study_constraints:
        study_checks["reserve"] = _all_known_checks(
            tuple(
                True
                if item.reserve_status is ReserveStatus.MEETS_RESERVE
                else False
                if item.reserve_status is ReserveStatus.BELOW_RESERVE
                else None
                for item in selected
            )
        )
        reserve_thresholds = {
            item.stage_id: item.reserve_threshold for item in selected
        }
    has_requirement = bool(
        case.required_channels
        or case.required_stage_ids
        or case.required_study_constraints
    )
    overall = (
        _all_known_checks((channels_met, thermal_met, *study_checks.values()))
        if has_requirement
        else None
    )
    return OperatingCaseResult(
        case_id=case.case_id,
        workload_id=case.workload_id,
        kind=case.kind,
        required_for_decision=case.required_for_design,
        required_channels=required,
        available_channels=available,
        channel_requirements_met=channels_met,
        thermal_limits_met=thermal_met,
        study_constraints_met=study_checks,
        required_reserve_thresholds=reserve_thresholds,
        overall_requirements_met=overall,
        smallest_stage_margin_w=min(margins) if margins else None,
    )
