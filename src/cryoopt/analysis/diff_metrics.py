"""Extract the metrics that can be compared across scenarios."""

from collections.abc import Callable
from dataclasses import dataclass

from cryoopt.analysis.diff_models import MetricId
from cryoopt.contracts.balances import StageBalance


@dataclass(frozen=True, slots=True)
class MetricDefinition:
    metric_id: MetricId
    unit: str
    extract: Callable[[StageBalance], float | None]


METRIC_REGISTRY = tuple(
    sorted(
        (
            MetricDefinition(
                MetricId.SIGNED_BALANCE,
                "W",
                lambda stage: stage.signed_balance_w,
            ),
            MetricDefinition(
                MetricId.COOLING_REQUIRED,
                "W",
                lambda stage: stage.cooling_required_w,
            ),
            MetricDefinition(
                MetricId.CAPACITY_REQUIRED,
                "W",
                lambda stage: stage.capacity_required_w,
            ),
            MetricDefinition(
                MetricId.CAPACITY,
                "W",
                lambda stage: stage.capacity_w,
            ),
            MetricDefinition(MetricId.MARGIN, "W", lambda stage: stage.margin_w),
            MetricDefinition(
                MetricId.UTILIZATION,
                "1",
                lambda stage: stage.utilization,
            ),
            MetricDefinition(
                MetricId.RESERVE_FRACTION,
                "1",
                lambda stage: stage.reserve_fraction,
            ),
        ),
        key=lambda item: item.metric_id,
    )
)
