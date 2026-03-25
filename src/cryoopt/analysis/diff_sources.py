"""Look up the original stage and cable values for each metric."""

from cryoopt.analysis.diff_metrics import (
    CableMetricDefinition,
    MetricDefinition,
)
from cryoopt.analysis.diff_models import (
    ComparableScenario,
    ScenarioOutcome,
    SourceValueStatus,
    UnavailableScenario,
)
from cryoopt.contracts.cable_results import CableAssemblyResult
from cryoopt.contracts.status import ApplicabilityStatus, CalculationStatus

type DiffMetricDefinition = MetricDefinition | CableMetricDefinition


def source_value(
    outcome: ScenarioOutcome,
    target_id: str,
    metric: DiffMetricDefinition,
) -> tuple[float | None, SourceValueStatus]:
    if isinstance(outcome, UnavailableScenario):
        return None, SourceValueStatus.OUTCOME_UNAVAILABLE
    if isinstance(metric, MetricDefinition):
        stage = next(
            (item for item in outcome.stage_balances if item.stage_id == target_id),
            None,
        )
        if stage is None:
            return None, SourceValueStatus.STAGE_MISSING
        value = metric.extract(stage)
    else:
        cable = _cable(outcome, target_id)
        if cable is None:
            return None, SourceValueStatus.CABLE_MISSING
        if cable.trade is None:
            return None, SourceValueStatus.CABLE_UNAVAILABLE
        value = metric.extract(cable.trade)
    if value is None:
        return None, SourceValueStatus.METRIC_UNAVAILABLE
    return value, SourceValueStatus.AVAILABLE


def outcome_is_eligible(outcome: ScenarioOutcome) -> bool:
    return (
        isinstance(outcome, ComparableScenario)
        and outcome.system_balance.calculation_status is CalculationStatus.COMPLETE
        and outcome.system_balance.applicability_status
        is ApplicabilityStatus.APPLICABLE
    )


def target_is_eligible(
    outcome: ScenarioOutcome,
    target_id: str,
    metric: DiffMetricDefinition,
) -> bool:
    if not outcome_is_eligible(outcome):
        return False
    if isinstance(metric, MetricDefinition):
        return True
    assert isinstance(outcome, ComparableScenario)
    cable = _cable(outcome, target_id)
    if cable is None:
        return True
    return (
        cable.calculation_status is CalculationStatus.COMPLETE
        and cable.applicability_status is ApplicabilityStatus.APPLICABLE
    )


def _cable(outcome: ComparableScenario, cable_id: str) -> CableAssemblyResult | None:
    return next(
        (item for item in outcome.cable_results if item.cable_id == cable_id),
        None,
    )
