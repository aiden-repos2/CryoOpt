"""Explicit canonical-input field policy for project contracts."""

from dataclasses import dataclass

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.cables import (
    CableAnchor,
    CableAssembly,
    CableConstituent,
    ElectricalMetricSelection,
    InlineCableRecord,
    RfTradeCase,
)
from cryoopt.contracts.capacity import (
    CapacityKnot,
    CapacitySelection,
    ConstantCapacity,
    InlineCapacityRecord,
    TabulatedCapacity,
)
from cryoopt.contracts.catalog import CatalogManifestReference, RecordReference
from cryoopt.contracts.heat_sources import (
    CountedEmpiricalHeatSource,
    DcI2RSource,
    DcViSource,
    DepositionFraction,
    EmpiricalHeatSource,
    FixedHeatSource,
    MeasuredRealPowerSource,
)
from cryoopt.contracts.material_records import (
    ConductivityKnot,
    ConstantConductivity,
    InlineMaterialRecord,
    TabulatedConductivity,
    TemperatureDomain,
)
from cryoopt.contracts.project import (
    AnalysisSettings,
    ModelPolicy,
    NumericalPolicyReference,
    Scenario,
    SystemProject,
)
from cryoopt.contracts.system import SystemDefinition
from cryoopt.contracts.thermal_nodes import ThermalNode
from cryoopt.contracts.thermal_paths import (
    ConductiveSupport,
    InlineRadiationRecord,
    RadiationEnclosure,
    RadiationSurface,
)


@dataclass(frozen=True, slots=True)
class FieldPolicy:
    included: frozenset[str]
    excluded: frozenset[str] = frozenset()
    ordered: frozenset[str] = frozenset()


def _fields(names: str) -> frozenset[str]:
    return frozenset(names.split())


_POLICIES: dict[type[FrozenContract], FieldPolicy] = {
    SystemProject: FieldPolicy(
        _fields("schema_version project_id catalog_manifests scenarios model_policy"),
        _fields("metadata migration_history display_preferences extensions"),
    ),
    Scenario: FieldPolicy(
        _fields("scenario_id system analysis_settings"),
        _fields("name description assumption_notes extensions"),
    ),
    ModelPolicy: FieldPolicy(
        _fields("numerical_policy physical_constants_version model_versions")
    ),
    NumericalPolicyReference: FieldPolicy(_fields("policy_id version")),
    AnalysisSettings: FieldPolicy(_fields("reserve_threshold stage_reserve_overrides")),
    CatalogManifestReference: FieldPolicy(
        _fields(
            "catalog_id catalog_version content_hash source_kind "
            "expected_evidence_status expected_licensing_status"
        ),
        _fields("resource_path"),
    ),
    RecordReference: FieldPolicy(
        _fields("source_kind catalog_id record_id record_version")
    ),
    SystemDefinition: FieldPolicy(
        _fields("nodes thermal_paths cable_assemblies heat_sources")
    ),
    ThermalNode: FieldPolicy(
        _fields("node_id role temperature capacity"), _fields("name source_note")
    ),
    CapacitySelection: FieldPolicy(
        _fields(
            "model_id model_version operating_configuration_id record "
            "contribution_accounting"
        )
    ),
    InlineCapacityRecord: FieldPolicy(
        _fields(
            "source_kind record_id record_version source_conditions capacity_basis "
            "baseline_configuration_id held_constant_conditions capacity_model"
        ),
        _fields("origin_note provenance"),
    ),
    ConstantCapacity: FieldPolicy(_fields("model_kind capacity temperature_domain")),
    TabulatedCapacity: FieldPolicy(
        _fields("model_kind knots"), ordered=_fields("knots")
    ),
    CapacityKnot: FieldPolicy(_fields("temperature capacity")),
    TemperatureDomain: FieldPolicy(_fields("minimum maximum")),
    ConductiveSupport: FieldPolicy(
        _fields(
            "kind path_id node_a node_b model_id model_version "
            "count length area material"
        )
    ),
    InlineMaterialRecord: FieldPolicy(
        _fields(
            "source_kind record_id record_version source_conditions "
            "material_grade conductivity_model"
        ),
        _fields("origin_note subject provenance"),
    ),
    ConstantConductivity: FieldPolicy(
        _fields("model_kind conductivity temperature_domain")
    ),
    TabulatedConductivity: FieldPolicy(
        _fields("model_kind knots"), ordered=_fields("knots")
    ),
    ConductivityKnot: FieldPolicy(_fields("temperature conductivity")),
    RadiationEnclosure: FieldPolicy(
        _fields(
            "kind path_id node_a node_b model_id model_version surface_a surface_b "
            "view_factor_a_to_b enclosure_id evidence"
        )
    ),
    RadiationSurface: FieldPolicy(_fields("surface_id area emissivity")),
    InlineRadiationRecord: FieldPolicy(
        _fields(
            "source_kind record_id record_version source_conditions temperature_domain"
        ),
        _fields("origin_note subject geometry_description provenance"),
    ),
    CableAssembly: FieldPolicy(
        _fields(
            "cable_id model_id model_version count construction anchors "
            "electrical_metric rf_trade_case connector_notes omissions "
            "thermalization_assumptions"
        ),
        ordered=_fields("anchors"),
    ),
    InlineCableRecord: FieldPolicy(
        _fields(
            "source_kind record_id record_version source_conditions constituents "
            "phase_velocity velocity_factor attenuation_rate "
            "attenuation_reference_frequency attenuation_reference_temperature "
            "attenuation_conditions"
        ),
        _fields("origin_note subject provenance"),
    ),
    CableConstituent: FieldPolicy(
        _fields("constituent_id multiplicity cross_section material density")
    ),
    CableAnchor: FieldPolicy(_fields("node_id path_position")),
    ElectricalMetricSelection: FieldPolicy(_fields("frequency reference_temperature")),
    RfTradeCase: FieldPolicy(_fields("frequency input_power")),
    DepositionFraction: FieldPolicy(_fields("stage_id fraction")),
    FixedHeatSource: FieldPolicy(
        _fields(
            "source_id model_id model_version receiving_stage_id power category "
            "origin_kind kind"
        ),
        _fields("source_note"),
    ),
    EmpiricalHeatSource: FieldPolicy(
        _fields(
            "source_id model_id model_version receiving_stage_id power category "
            "origin_kind kind validity_conditions"
        ),
        _fields("source_note"),
    ),
    CountedEmpiricalHeatSource: FieldPolicy(
        _fields(
            "source_id model_id model_version receiving_stage_id power_per_line count "
            "category origin_kind kind validity_conditions"
        ),
        _fields("source_note"),
    ),
    DcI2RSource: FieldPolicy(
        _fields(
            "source_id model_id model_version deposition origin_kind kind current "
            "resistance duty_factor"
        ),
        _fields("source_note"),
    ),
    DcViSource: FieldPolicy(
        _fields(
            "source_id model_id model_version deposition origin_kind kind voltage "
            "current duty_factor"
        ),
        _fields("source_note"),
    ),
    MeasuredRealPowerSource: FieldPolicy(
        _fields(
            "source_id model_id model_version deposition origin_kind kind average_power"
        ),
        _fields("source_note"),
    ),
}


def field_policy(model: FrozenContract) -> FieldPolicy:
    policy = _POLICIES.get(type(model))
    if policy is None:
        from cryoopt.normalization.policy_v2 import V2_POLICIES

        policy = V2_POLICIES.get(type(model))
        if policy is None:
            raise TypeError(f"no canonical-input policy for {type(model).__name__}")
    _validate_policy(type(model), policy)
    return policy


def validate_policy_definitions() -> None:
    from cryoopt.normalization.policy_v2 import V2_POLICIES

    for contract, policy in _POLICIES.items():
        _validate_policy(contract, policy)
    for contract, policy in V2_POLICIES.items():
        _validate_policy(contract, policy)


def _validate_policy(contract: type[FrozenContract], policy: FieldPolicy) -> None:
    classified = policy.included | policy.excluded
    actual = frozenset(contract.model_fields)
    if classified != actual or not policy.ordered <= policy.included:
        raise RuntimeError(f"stale canonical-input policy for {contract.__name__}")
