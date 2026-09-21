"""Find stages with different cooling curve conditions."""

from cryoopt.contracts.diff import ScenarioDiff, StageMetricId

CAPACITY_CONDITION_CODE = "COMPARISON_CAPACITY_CONDITIONS_DIFFER"
CAPACITY_DERIVED_METRICS = frozenset(
    (
        StageMetricId.CAPACITY_REQUIRED,
        StageMetricId.CAPACITY,
        StageMetricId.MARGIN,
        StageMetricId.UTILIZATION,
        StageMetricId.RESERVE_FRACTION,
    )
)


def capacity_condition_warning_targets(
    diff: ScenarioDiff,
) -> frozenset[tuple[str, str]]:
    targets = set()
    for diagnostic in diff.diagnostics:
        stage_id = diagnostic.context.get("stage_id")
        scenario_id = diagnostic.object_id
        if (
            diagnostic.code == CAPACITY_CONDITION_CODE
            and scenario_id is not None
            and isinstance(stage_id, str)
            and diagnostic.path == f"/outcomes/{scenario_id}/capacity/{stage_id}"
        ):
            targets.add((scenario_id, stage_id))
    return frozenset(targets)
