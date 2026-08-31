"""Read optimization metrics from verified forward-run fields only."""

from dataclasses import dataclass

from cryoopt.contracts.optimization_problem import MetricTarget
from cryoopt.contracts.optimization_result import MetricValue
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.status import ApplicabilityStatus, CalculationStatus


@dataclass(frozen=True, slots=True)
class MetricReading:
    result: MetricValue
    missing_kind: str | None = None


def read_optimization_metric(metric: MetricTarget, run: AnalysisRunV2) -> MetricReading:
    """Return a value only when its selected forward result is applicable."""
    if metric.metric_id.startswith("stage_"):
        return _stage_metric(metric, run)
    if metric.metric_id == "smallest_stage_margin_w":
        case = run.study_results.operating_case
        if case is None or not case.required_for_decision:
            return _missing(metric, "required operating case is unavailable")
        declared = run.input.calculation_scenario_snapshot.operating_case
        if declared is None or not declared.required_stage_ids:
            return _missing(metric, "required stage set is empty")
        readings = tuple(
            _stage_metric(
                MetricTarget(
                    metric_id="stage_margin_w",
                    case_id=metric.case_id,
                    target_id=stage_id,
                ),
                run,
            )
            for stage_id in declared.required_stage_ids
        )
        if any(item.result.value is None for item in readings):
            return _missing(metric, "required stage margin is unavailable")
        return _number(metric, case.smallest_stage_margin_w)
    if metric.metric_id == "ownership_total":
        cost = run.study_results.cost
        if cost is None or cost.outcome.state != "available":
            return _missing(metric, "complete supplied cost result is unavailable")
        if cost.missing_categories:
            return _missing(metric, "cost categories remain missing")
        return _number(metric, cost.ownership_total)
    if metric.metric_id == "required_circulation_mol_s":
        flow = run.study_results.circulation
        if flow is None:
            return _missing(metric, "circulation study is absent")
        if (
            flow.outcome.state == "out_of_domain"
            or flow.applicability == "out_of_domain"
        ):
            return _missing(
                metric, "circulation model is out of domain", "out_of_domain"
            )
        if flow.outcome.state != "available" or flow.applicability != "applicable":
            return _missing(metric, "circulation result is not applicable")
        return _number(metric, flow.required_flow_mol_s)
    if metric.metric_id in ("excited_population", "readout_occupation"):
        device = run.study_results.device
        if device is None:
            return _missing(metric, "device study is absent")
        if device.outcome.state == "out_of_domain":
            return _missing(metric, "device model is out of domain", "out_of_domain")
        if device.outcome.state != "available":
            return _missing(metric, "device result is unavailable")
        value = (
            device.excited_population
            if metric.metric_id == "excited_population"
            else device.readout_occupation
        )
        return _number(metric, value)
    return _cable_metric(metric, run)


def _stage_metric(metric: MetricTarget, run: AnalysisRunV2) -> MetricReading:
    stage = next(
        (item for item in run.stage_balances if item.stage_id == metric.target_id),
        None,
    )
    if stage is None:
        return _missing(metric, f"stage {metric.target_id} is absent")
    if stage.applicability_status is ApplicabilityStatus.OUT_OF_DOMAIN:
        return _missing(metric, "stage result is out of domain", "out_of_domain")
    if (
        stage.calculation_status is not CalculationStatus.COMPLETE
        or stage.applicability_status is not ApplicabilityStatus.APPLICABLE
    ):
        return _missing(metric, "stage result is incomplete or screening-only")
    values = {
        "stage_cooling_required_w": stage.cooling_required_w,
        "stage_capacity_required_w": stage.capacity_required_w,
        "stage_margin_w": stage.margin_w,
    }
    if stage.capacity_basis is None:
        return _missing(metric, "stage capacity basis is unavailable")
    return _number(metric, values[metric.metric_id])


def _cable_metric(metric: MetricTarget, run: AnalysisRunV2) -> MetricReading:
    cable = next(
        (item for item in run.cable_results if item.cable_id == metric.target_id),
        None,
    )
    if cable is None:
        return _missing(metric, f"cable {metric.target_id} is absent")
    if cable.applicability_status is ApplicabilityStatus.OUT_OF_DOMAIN:
        return _missing(metric, "cable model is out of domain", "out_of_domain")
    if (
        cable.calculation_status is not CalculationStatus.COMPLETE
        or cable.applicability_status is not ApplicabilityStatus.APPLICABLE
        or cable.trade is None
    ):
        return _missing(metric, "cable result is incomplete or screening-only")
    values = {
        "cable_mass_kg": cable.trade.mass_kg,
        "cable_delay_s": cable.trade.delay_s,
        "cable_attenuation_db": cable.trade.attenuation_db,
    }
    if metric.metric_id == "cable_attenuation_db" and (
        cable.trade.attenuation_basis != "reference_condition_estimate"
    ):
        return _missing(metric, "matching attenuation reference is unavailable")
    return _number(metric, values[metric.metric_id])


def _number(metric: MetricTarget, value: float | None) -> MetricReading:
    if value is None:
        return _missing(metric, "selected metric has no computed value")
    return MetricReading(MetricValue(metric=metric, value=value))


def _missing(metric: MetricTarget, reason: str, kind: str = "unknown") -> MetricReading:
    return MetricReading(
        MetricValue(metric=metric, missing_reason=reason),
        missing_kind=kind,
    )


__all__ = ["MetricReading", "read_optimization_metric"]
