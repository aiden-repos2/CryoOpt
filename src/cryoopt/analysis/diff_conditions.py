"""Flag differences in the conditions used to measure cooling curves."""

from cryoopt.analysis.diff_diagnostics import diff_diagnostic
from cryoopt.analysis.diff_models import ComparableScenario, ScenarioOutcome
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.diff_disclosure import CAPACITY_CONDITION_CODE


def capacity_condition_diagnostics(
    baseline: ScenarioOutcome,
    outcomes: tuple[ScenarioOutcome, ...],
) -> tuple[Diagnostic, ...]:
    if not isinstance(baseline, ComparableScenario):
        return ()
    baseline_by_stage = {item.stage_id: item for item in baseline.capacity_conditions}
    diagnostics = []
    for outcome in outcomes:
        if not isinstance(outcome, ComparableScenario):
            continue
        for conditions in outcome.capacity_conditions:
            original = baseline_by_stage.get(conditions.stage_id)
            if original is None:
                continue
            differing = tuple(
                field
                for field in ("source_conditions", "held_constant_conditions")
                if getattr(original, field) != getattr(conditions, field)
            )
            if differing:
                diagnostics.append(
                    diff_diagnostic(
                        CAPACITY_CONDITION_CODE,
                        "Capacity-source conditions differ from the baseline; "
                        "deltas compare authored scenarios without normalizing "
                        "the source conditions.",
                        f"/outcomes/{outcome.scenario_id}/capacity/{conditions.stage_id}",
                        object_id=outcome.scenario_id,
                        context={
                            "baseline_scenario_id": baseline.scenario_id,
                            "stage_id": conditions.stage_id,
                            "differing_fields": list(differing),
                        },
                    )
                )
    return tuple(diagnostics)
