"""Identify metric meanings that must match before candidates are ranked."""

import json

from cryoopt.contracts.cables import InlineCableRecord
from cryoopt.contracts.optimization_problem import MetricTarget
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.study_devices import (
    QubitEquilibriumRequest,
    ReadoutOccupationRequest,
)


def metric_basis(metric: MetricTarget, run: AnalysisRunV2) -> tuple[object, ...]:
    """Identify the assumptions held fixed across candidate designs."""
    scenario = run.input.calculation_scenario_snapshot
    study = scenario.study
    if (
        metric.metric_id.startswith("stage_")
        or metric.metric_id == "smallest_stage_margin_w"
    ):
        ids = (
            (metric.target_id,)
            if metric.target_id is not None
            else scenario.operating_case.required_stage_ids
            if scenario.operating_case is not None
            else ()
        )
        stages = {item.stage_id: item for item in run.stage_balances}
        roles = {item.node_id: item.role for item in scenario.system.nodes}
        return tuple(
            (stage_id, roles.get(stage_id), stages[stage_id].capacity_basis)
            for stage_id in ids
            if stage_id in stages
        )
    if metric.metric_id == "ownership_total":
        cost = run.study_results.cost
        return (
            ()
            if cost is None
            else (
                cost.currency,
                cost.price_year,
                cost.horizon_years,
            )
        )
    if metric.metric_id == "required_circulation_mol_s":
        request = study.circulation if study is not None else None
        if request is None:
            return ()
        return (
            request.model_id,
            request.model_version,
            request.mxc_stage_id,
            request.model_kind,
            request.inlet_temperature.to_si("K"),
            request.heat_load_source,
            request.heat_load_basis,
            request.specified_heat.to_si("W")
            if request.specified_heat is not None
            else None,
            request.beta.to_si("J/(mol*K^2)") if request.beta is not None else None,
        )
    if metric.metric_id in ("excited_population", "readout_occupation"):
        device_request = study.device if study is not None else None
        if device_request is None:
            return ()
        selected: QubitEquilibriumRequest | ReadoutOccupationRequest | None
        if metric.metric_id == "excited_population":
            selected = device_request.qubit
            budget = selected.max_excited_population if selected is not None else None
        else:
            selected = device_request.readout
            budget = selected.max_occupation if selected is not None else None
        if selected is None:
            return ()
        return (
            device_request.model_id,
            device_request.model_version,
            selected.stage_id,
            selected.frequency.to_si("Hz"),
            json.dumps(selected.temperature.model_dump(mode="json"), sort_keys=True),
            budget,
        )
    cable = next(
        (
            item
            for item in scenario.system.cable_assemblies
            if item.cable_id == metric.target_id
        ),
        None,
    )
    if cable is None:
        return ()
    if metric.metric_id == "cable_attenuation_db":
        construction = cable.construction
        return (
            cable.electrical_metric.frequency.to_si("Hz")
            if cable.electrical_metric is not None
            else None,
            cable.electrical_metric.reference_temperature.to_si("K")
            if cable.electrical_metric is not None
            else None,
            construction.attenuation_reference_frequency.to_si("Hz")
            if isinstance(construction, InlineCableRecord)
            and construction.attenuation_reference_frequency is not None
            else None,
            construction.attenuation_reference_temperature.to_si("K")
            if isinstance(construction, InlineCableRecord)
            and construction.attenuation_reference_temperature is not None
            else None,
            construction.attenuation_conditions
            if isinstance(construction, InlineCableRecord)
            else (),
        )
    if metric.metric_id == "cable_delay_s":
        construction = cable.construction
        return (
            cable.cable_id,
            construction.source_conditions
            if isinstance(construction, InlineCableRecord)
            else (),
        )
    return (cable.cable_id,)


__all__ = ["metric_basis"]
