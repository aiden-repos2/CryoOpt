"""Scenario inputs, metric values and differences from the baseline."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from cryoopt.contracts.balances import StageBalance, SystemBalance
from cryoopt.contracts.cable_results import CableAssemblyResult
from cryoopt.contracts.diagnostics import Diagnostic


class DiffStatus(StrEnum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    FAILED = "failed"


class MetricId(StrEnum):
    SIGNED_BALANCE = "signed_balance"
    COOLING_REQUIRED = "cooling_required"
    CAPACITY_REQUIRED = "capacity_required"
    CAPACITY = "capacity"
    MARGIN = "margin"
    UTILIZATION = "utilization"
    RESERVE_FRACTION = "reserve_fraction"


class CableMetricId(StrEnum):
    MASS = "mass"
    DELAY = "delay"
    ATTENUATION = "attenuation"
    INPUT_POWER = "input_power"
    OUTPUT_POWER = "output_power"
    LOST_POWER = "lost_power"


class MetricScope(StrEnum):
    STAGE = "stage"
    CABLE = "cable"


class SourceValueStatus(StrEnum):
    AVAILABLE = "available"
    OUTCOME_UNAVAILABLE = "outcome_unavailable"
    STAGE_MISSING = "stage_missing"
    CABLE_MISSING = "cable_missing"
    CABLE_UNAVAILABLE = "cable_unavailable"
    METRIC_UNAVAILABLE = "metric_unavailable"


class DeltaStatus(StrEnum):
    AVAILABLE = "available"
    OUTCOME_INELIGIBLE = "outcome_ineligible"
    BASELINE_INELIGIBLE = "baseline_ineligible"
    SOURCE_UNAVAILABLE = "source_unavailable"
    BASELINE_UNAVAILABLE = "baseline_unavailable"
    RELATIVE_UNDEFINED = "relative_undefined"
    NUMERIC_INVALID = "numeric_invalid"


@dataclass(frozen=True, slots=True)
class EngineBasis:
    package_version: str
    build_id: str | None = None


@dataclass(frozen=True, slots=True, order=True)
class CatalogManifestBasis:
    catalog_id: str
    catalog_version: str
    manifest_hash: str


@dataclass(frozen=True, slots=True)
class DiffBasis:
    project_id: str
    source_checksum: str
    project_fingerprint: str
    fingerprint_policy: str
    engine: EngineBasis
    model_versions: tuple[tuple[str, str], ...]
    catalog_manifests: tuple[CatalogManifestBasis, ...]
    numerical_policy_id: str
    numerical_policy_version: int
    physical_constants_version: str

    def __post_init__(self) -> None:
        models = tuple(sorted(self.model_versions))
        catalogs = tuple(sorted(self.catalog_manifests))
        if len({model_id for model_id, _ in models}) != len(models):
            raise ValueError("scenario basis model IDs must be unique")
        if len({item.catalog_id for item in catalogs}) != len(catalogs):
            raise ValueError("scenario basis catalog IDs must be unique")
        object.__setattr__(self, "model_versions", models)
        object.__setattr__(self, "catalog_manifests", catalogs)


@dataclass(frozen=True, slots=True)
class CapacitySourceConditions:
    stage_id: str
    source_conditions: tuple[str, ...]
    held_constant_conditions: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "source_conditions", tuple(sorted(self.source_conditions))
        )
        object.__setattr__(
            self,
            "held_constant_conditions",
            tuple(sorted(self.held_constant_conditions)),
        )


@dataclass(frozen=True, slots=True)
class ComparableScenario:
    scenario_id: str
    basis: DiffBasis
    stage_balances: tuple[StageBalance, ...]
    system_balance: SystemBalance
    diagnostics: tuple[Diagnostic, ...] = ()
    source_result_fingerprint: str | None = None
    cable_results: tuple[CableAssemblyResult, ...] = ()
    capacity_conditions: tuple[CapacitySourceConditions, ...] = ()

    def __post_init__(self) -> None:
        stages = tuple(sorted(self.stage_balances, key=lambda item: item.stage_id))
        cables = tuple(sorted(self.cable_results, key=lambda item: item.cable_id))
        conditions = tuple(
            sorted(self.capacity_conditions, key=lambda item: item.stage_id)
        )
        if tuple(stage.stage_id for stage in stages) != self.system_balance.stage_ids:
            raise ValueError("scenario stages must match its system balance")
        if len({item.cable_id for item in cables}) != len(cables):
            raise ValueError("scenario cable result IDs must be unique")
        if len({item.stage_id for item in conditions}) != len(conditions):
            raise ValueError("capacity condition stage IDs must be unique")
        if not {item.stage_id for item in conditions}.issubset(
            {stage.stage_id for stage in stages}
        ):
            raise ValueError("capacity conditions require a scenario stage")
        object.__setattr__(self, "stage_balances", stages)
        object.__setattr__(self, "cable_results", cables)
        object.__setattr__(self, "capacity_conditions", conditions)
        object.__setattr__(self, "diagnostics", _ordered(self.diagnostics))


@dataclass(frozen=True, slots=True)
class UnavailableScenario:
    scenario_id: str
    basis: DiffBasis
    diagnostics: tuple[Diagnostic, ...] = ()
    source_report_fingerprint: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "diagnostics", _ordered(self.diagnostics))


type ScenarioOutcome = ComparableScenario | UnavailableScenario


@dataclass(frozen=True, slots=True)
class DiffCell:
    scenario_id: str
    source_value: float | None
    source_status: SourceValueStatus
    absolute_delta: float | None
    absolute_status: DeltaStatus
    relative_delta: float | None
    relative_status: DeltaStatus
    diagnostic_codes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class MetricDiff:
    stage_id: str | None
    metric_id: MetricId | CableMetricId
    unit: str
    cells: tuple[DiffCell, ...]
    scope: MetricScope = MetricScope.STAGE
    cable_id: str | None = None

    def __post_init__(self) -> None:
        has_stage = self.stage_id is not None
        has_cable = self.cable_id is not None
        if self.scope is MetricScope.STAGE and (not has_stage or has_cable):
            raise ValueError("stage metric rows require only a stage ID")
        if self.scope is MetricScope.CABLE and (has_stage or not has_cable):
            raise ValueError("cable metric rows require only a cable ID")
        if self.scope is MetricScope.STAGE and not isinstance(self.metric_id, MetricId):
            raise ValueError("stage rows require a stage metric")
        if self.scope is MetricScope.CABLE and not isinstance(
            self.metric_id, CableMetricId
        ):
            raise ValueError("cable rows require a cable metric")

    @property
    def target_id(self) -> str:
        target = self.stage_id if self.scope is MetricScope.STAGE else self.cable_id
        assert target is not None
        return target


@dataclass(frozen=True, slots=True)
class ScenarioDeltas:
    baseline_scenario_id: str
    outcomes: tuple[ScenarioOutcome, ...]
    metrics: tuple[MetricDiff, ...]
    status: DiffStatus
    diagnostics: tuple[Diagnostic, ...]
    diff_version: Literal[1] = 1


def _ordered(diagnostics: tuple[Diagnostic, ...]) -> tuple[Diagnostic, ...]:
    return tuple(
        sorted(
            diagnostics,
            key=lambda item: (item.path, item.code, item.object_id or ""),
        )
    )
