"""Extract the metrics that can be compared across scenarios."""

from collections.abc import Callable
from dataclasses import dataclass

from cryoopt.analysis.diff_models import CableMetricId, MetricId
from cryoopt.contracts.balances import StageBalance
from cryoopt.contracts.cable_results import CableTradeResult


@dataclass(frozen=True, slots=True)
class MetricDefinition:
    metric_id: MetricId
    unit: str
    extract: Callable[[StageBalance], float | None]


@dataclass(frozen=True, slots=True)
class CableMetricDefinition:
    metric_id: CableMetricId
    unit: str
    extract: Callable[[CableTradeResult], float | None]


STAGE_METRIC_REGISTRY = tuple(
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

CABLE_METRIC_REGISTRY = tuple(
    sorted(
        (
            CableMetricDefinition(
                CableMetricId.MASS, "kg", lambda trade: trade.mass_kg
            ),
            CableMetricDefinition(
                CableMetricId.DELAY, "s", lambda trade: trade.delay_s
            ),
            CableMetricDefinition(
                CableMetricId.ATTENUATION,
                "dB",
                lambda trade: trade.attenuation_db,
            ),
            CableMetricDefinition(
                CableMetricId.INPUT_POWER,
                "W",
                lambda trade: trade.input_power_w,
            ),
            CableMetricDefinition(
                CableMetricId.OUTPUT_POWER,
                "W",
                lambda trade: trade.output_power_w,
            ),
            CableMetricDefinition(
                CableMetricId.LOST_POWER,
                "W",
                lambda trade: trade.lost_power_w,
            ),
        ),
        key=lambda item: item.metric_id,
    )
)

# Retain the original public name for stage-only callers.
METRIC_REGISTRY = STAGE_METRIC_REGISTRY
