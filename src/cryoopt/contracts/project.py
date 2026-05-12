"""Version-one editable project and scenario contracts."""

from typing import Literal

from pydantic import Field, FiniteFloat, JsonValue, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.catalog import (
    CatalogManifestReference,
    ConditionText,
    RecordReference,
)
from cryoopt.contracts.identifiers import (
    Identifier,
    ModelId,
    Version,
    duplicate_values,
)
from cryoopt.contracts.immutable_mapping import FrozenMapping
from cryoopt.contracts.metadata import Extensions, MigrationRecord, ProjectMetadata
from cryoopt.contracts.model_selections import (
    SYSTEM_MODEL_IDS,
    selected_model_versions,
)
from cryoopt.contracts.record_references import record_references
from cryoopt.contracts.system import SystemDefinition
from cryoopt.contracts.thermal_nodes import NodeRole
from cryoopt.validation_limits import MAX_SCENARIOS


class NumericalPolicyReference(FrozenContract):
    policy_id: Literal["NUM-001"]
    version: int = Field(ge=1)


class ModelPolicy(FrozenContract):
    numerical_policy: NumericalPolicyReference
    physical_constants_version: Version
    model_versions: FrozenMapping[ModelId, Version]


class AnalysisSettings(FrozenContract):
    reserve_threshold: FiniteFloat | None = Field(default=None, ge=0.0, lt=1.0)
    stage_reserve_overrides: FrozenMapping[Identifier, FiniteFloat] = Field(
        default_factory=dict
    )

    @model_validator(mode="after")
    def validate_overrides(self) -> "AnalysisSettings":
        if any(
            not 0.0 <= float(value) < 1.0
            for value in self.stage_reserve_overrides.values()
        ):
            raise ValueError("stage reserve overrides must be in [0, 1)")
        return self


class Scenario(FrozenContract):
    scenario_id: Identifier
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=3000)
    system: SystemDefinition
    analysis_settings: AnalysisSettings = AnalysisSettings()
    assumption_notes: tuple[ConditionText, ...] = ()
    extensions: Extensions = Field(default_factory=dict)


class SystemProject(FrozenContract):
    """Editable, versioned project intent with no calculated result fields."""

    schema_version: Literal[1] = 1
    project_id: Identifier
    metadata: ProjectMetadata
    catalog_manifests: tuple[CatalogManifestReference, ...] = ()
    scenarios: tuple[Scenario, ...] = Field(min_length=1, max_length=MAX_SCENARIOS)
    model_policy: ModelPolicy
    migration_history: tuple[MigrationRecord, ...] = ()
    display_preferences: FrozenMapping[str, JsonValue] = Field(default_factory=dict)
    extensions: Extensions = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_project_identity(self) -> "SystemProject":
        scenario_duplicates = duplicate_values(
            tuple(item.scenario_id for item in self.scenarios)
        )
        if scenario_duplicates:
            raise ValueError(
                f"duplicate scenario IDs: {', '.join(scenario_duplicates)}"
            )
        catalog_duplicates = duplicate_values(
            tuple(item.catalog_id for item in self.catalog_manifests)
        )
        if catalog_duplicates:
            raise ValueError(f"duplicate catalog IDs: {', '.join(catalog_duplicates)}")
        if len(self.metadata.tags) != len(set(self.metadata.tags)):
            raise ValueError("metadata tags must be unique")
        self._validate_record_references()
        self._validate_model_policy()
        self._validate_stage_overrides()
        return self

    def _validate_record_references(self) -> None:
        declared = {item.catalog_id for item in self.catalog_manifests}
        referenced = {
            reference.catalog_id
            for scenario in self.scenarios
            for reference in record_references(scenario.system)
        }
        missing = sorted(referenced - declared)
        if missing:
            names = ", ".join(missing)
            raise ValueError(f"record references undeclared catalogs: {names}")
        unused = sorted(declared - referenced)
        has_catalog_construction = any(
            isinstance(cable.construction, RecordReference)
            for scenario in self.scenarios
            for cable in scenario.system.cable_assemblies
        )
        # A catalog cable may refer to a material in another declared catalog.
        # Only resolution can establish its complete dependency set.
        if unused and not has_catalog_construction:
            raise ValueError("catalog manifests must be referenced by a record")

    def _validate_model_policy(self) -> None:
        selections = [
            selection
            for scenario in self.scenarios
            for selection in selected_model_versions(scenario.system)
        ]
        selected_ids = SYSTEM_MODEL_IDS | {model_id for model_id, _ in selections}
        policy_ids = set(self.model_policy.model_versions)
        if selected_ids != policy_ids:
            raise ValueError("model policy must list exactly the selected model IDs")
        for model_id, version in selections:
            if self.model_policy.model_versions[model_id] != version:
                raise ValueError(f"model policy version does not match {model_id}")

    def _validate_stage_overrides(self) -> None:
        for scenario in self.scenarios:
            stage_ids = {
                node.node_id
                for node in scenario.system.nodes
                if node.role is NodeRole.REFRIGERATED_STAGE
            }
            overrides = set(scenario.analysis_settings.stage_reserve_overrides)
            unknown = overrides - stage_ids
            if unknown:
                raise ValueError("reserve overrides must reference refrigerated stages")
