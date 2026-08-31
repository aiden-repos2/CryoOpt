"""Finite, versioned optimization inputs independent of project JSON."""

from math import isfinite
from typing import Literal

from pydantic import Field, FiniteFloat, PositiveInt, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.cables import CableRecord
from cryoopt.contracts.catalog import CatalogManifestReference, RecordReference
from cryoopt.contracts.identifiers import Identifier, Sha256Digest, duplicate_values
from cryoopt.contracts.study_requests import OperatingCase

MetricId = Literal[
    "stage_cooling_required_w",
    "stage_capacity_required_w",
    "stage_margin_w",
    "smallest_stage_margin_w",
    "ownership_total",
    "required_circulation_mol_s",
    "excited_population",
    "readout_occupation",
    "cable_mass_kg",
    "cable_delay_s",
    "cable_attenuation_db",
]

STAGE_METRICS = frozenset(
    {"stage_cooling_required_w", "stage_capacity_required_w", "stage_margin_w"}
)
CABLE_METRICS = frozenset(
    {"cable_mass_kg", "cable_delay_s", "cable_attenuation_db"}
)
MAX_OPTIMIZATION_CANDIDATES = 500


class InputProjectRef(FrozenContract):
    project_id: Identifier
    project_fingerprint: Sha256Digest


class ConstructionOption(FrozenContract):
    option_id: Identifier
    construction: CableRecord
    catalog_manifest: CatalogManifestReference | None = None

    @model_validator(mode="after")
    def require_catalog_pin(self) -> "ConstructionOption":
        reference = self.construction
        if isinstance(reference, RecordReference):
            if (
                self.catalog_manifest is None
                or self.catalog_manifest.catalog_id != reference.catalog_id
            ):
                raise ValueError(
                    "catalog construction requires a matching manifest pin"
                )
        elif self.catalog_manifest is not None:
            raise ValueError("inline construction cannot declare a catalog manifest")
        return self


class CountOption(FrozenContract):
    option_id: Identifier
    count: PositiveInt


class GeneratedCableDomain(FrozenContract):
    assembly_id: Identifier
    construction_options: tuple[ConstructionOption, ...] = Field(min_length=1)
    count_options: tuple[CountOption, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_options(self) -> "GeneratedCableDomain":
        for options in (self.construction_options, self.count_options):
            if duplicate_values(tuple(item.option_id for item in options)):
                raise ValueError("option IDs must be unique within each decision")
        if len({item.count for item in self.count_options}) != len(self.count_options):
            raise ValueError("count options must represent distinct counts")
        return self


class AuthoredDesignOption(FrozenContract):
    option_id: Identifier
    project: InputProjectRef


class MetricTarget(FrozenContract):
    metric_id: MetricId
    case_id: Identifier
    target_id: Identifier | None = None

    @model_validator(mode="after")
    def validate_target(self) -> "MetricTarget":
        requires_target = self.metric_id in STAGE_METRICS | CABLE_METRICS
        if requires_target != (self.target_id is not None):
            raise ValueError("metric target ID must match the selected metric")
        return self


class OptimizationObjective(FrozenContract):
    metric: MetricTarget
    direction: Literal["min", "max"]


class OptimizationConstraint(FrozenContract):
    constraint_id: Identifier
    metric: MetricTarget
    relation: Literal["le", "ge"]
    bound: FiniteFloat
    absolute_tolerance: FiniteFloat = Field(default=0.0, ge=0.0)

    @model_validator(mode="after")
    def finite_tolerance_limit(self) -> "OptimizationConstraint":
        limit = (
            self.bound + self.absolute_tolerance
            if self.relation == "le"
            else self.bound - self.absolute_tolerance
        )
        if not isfinite(limit):
            raise ValueError("constraint bound with tolerance must remain finite")
        return self


class OptimizationProblem(FrozenContract):
    schema_version: Literal[1] = 1
    problem_id: Identifier
    mode: Literal["generated_cable", "authored"]
    source_project: InputProjectRef | None = None
    generated_cable: GeneratedCableDomain | None = None
    authored_designs: tuple[AuthoredDesignOption, ...] = ()
    required_cases: tuple[OperatingCase, ...] = Field(min_length=1)
    objectives: tuple[OptimizationObjective, ...] = Field(min_length=1, max_length=3)
    constraints: tuple[OptimizationConstraint, ...] = ()
    candidate_cap: int = Field(default=MAX_OPTIMIZATION_CANDIDATES, ge=1, le=500)
    intended_use: Literal["experimental"] = "experimental"

    @property
    def combination_count(self) -> int:
        if self.mode == "generated_cable":
            assert self.generated_cable is not None
            return len(self.generated_cable.construction_options) * len(
                self.generated_cable.count_options
            )
        return len(self.authored_designs)

    @model_validator(mode="after")
    def validate_problem(self) -> "OptimizationProblem":
        generated = self.mode == "generated_cable"
        if generated:
            if self.source_project is None or self.generated_cable is None:
                raise ValueError("generated mode requires one source and cable domain")
            if self.authored_designs:
                raise ValueError("generated mode cannot mix authored alternatives")
        else:
            if self.source_project is not None or self.generated_cable is not None:
                raise ValueError("authored mode cannot mix generated decisions")
            if not self.authored_designs:
                raise ValueError("authored mode requires alternatives")
        if duplicate_values(tuple(item.option_id for item in self.authored_designs)):
            raise ValueError("authored option IDs must be unique")
        project_pins = {
            item.project.project_fingerprint for item in self.authored_designs
        }
        if len(project_pins) != len(self.authored_designs):
            raise ValueError("authored alternatives need distinct project fingerprints")
        if duplicate_values(tuple(item.case_id for item in self.required_cases)):
            raise ValueError("required case IDs must be unique")
        if any(not case.required_for_design for case in self.required_cases):
            raise ValueError("all optimization cases must be required for design")
        if len({case.workload_id for case in self.required_cases}) != 1:
            raise ValueError("required cases must use the same workload")
        case_ids = {case.case_id for case in self.required_cases}
        metrics = tuple(item.metric for item in self.objectives)
        if len(set(metrics)) != len(metrics):
            raise ValueError("objectives must target distinct metrics")
        if duplicate_values(tuple(item.constraint_id for item in self.constraints)):
            raise ValueError("constraint IDs must be unique")
        if any(
            metric.case_id not in case_ids
            for metric in (*metrics, *(item.metric for item in self.constraints))
        ):
            raise ValueError("metrics must reference a required case")
        if generated and any(
            metric.metric_id == "ownership_total"
            for metric in (*metrics, *(item.metric for item in self.constraints))
        ):
            raise ValueError("generated cable changes lack candidate-specific costs")
        if self.combination_count > self.candidate_cap:
            raise ValueError(
                f"{self.combination_count} combinations exceed candidate cap "
                f"{self.candidate_cap}"
            )
        return self
