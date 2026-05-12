"""Catalog resolution from persisted project intent to a calculation view."""

from dataclasses import dataclass
from typing import TypeVar

from cryoopt.catalogs.registry import CatalogRegistry, CatalogResolutionError
from cryoopt.contracts.cables import (
    CableAssembly,
    CableConstituent,
    InlineCableRecord,
)
from cryoopt.contracts.capacity import InlineCapacityRecord
from cryoopt.contracts.catalog import CatalogManifestReference, RecordReference
from cryoopt.contracts.material_records import InlineMaterialRecord
from cryoopt.contracts.project import Scenario, SystemProject
from cryoopt.contracts.record_references import record_references
from cryoopt.contracts.system import SystemDefinition
from cryoopt.contracts.thermal_nodes import ThermalNode
from cryoopt.contracts.thermal_paths import (
    ConductiveSupport,
    InlineRadiationRecord,
    RadiationEnclosure,
    ThermalPath,
)

_RecordT = TypeVar(
    "_RecordT",
    InlineMaterialRecord,
    InlineCapacityRecord,
    InlineRadiationRecord,
    InlineCableRecord,
)


@dataclass(frozen=True, slots=True, order=True)
class CatalogResolutionTraceEntry:
    path: str
    catalog_id: str
    catalog_version: str
    catalog_content_hash: str
    record_id: str
    record_version: str
    record_type: str


@dataclass(frozen=True, slots=True)
class ResolvedProjectCatalogs:
    source_project: SystemProject
    calculation_project: SystemProject
    trace: tuple[CatalogResolutionTraceEntry, ...]


def resolve_project_catalogs(
    project: SystemProject,
    registry: CatalogRegistry,
) -> ResolvedProjectCatalogs:
    """Resolve every catalog reference without changing persisted project intent."""
    manifests = {item.catalog_id: item for item in project.catalog_manifests}
    for index, manifest in enumerate(project.catalog_manifests):
        try:
            registry.verify_manifest(manifest)
        except CatalogResolutionError as exc:
            raise _with_path(exc, f"/catalog_manifests/{index}") from exc

    resolver = _ProjectResolver(registry, manifests)
    try:
        scenarios = tuple(resolver.scenario(item) for item in project.scenarios)
    except CatalogResolutionError:
        raise
    except ValueError as exc:
        raise CatalogResolutionError(
            "CAT_RESOLVED_PROJECT_INVALID",
            "resolved catalog data is incompatible with the project",
            context={"error_type": type(exc).__name__, "detail": str(exc)},
        ) from exc

    consumed_catalogs = {item.catalog_id for item in resolver.trace}
    for index, manifest in enumerate(project.catalog_manifests):
        if manifest.catalog_id not in consumed_catalogs:
            raise CatalogResolutionError(
                "CAT_MANIFEST_UNUSED",
                "catalog manifest is not used by any resolved project record",
                context={
                    "catalog_id": manifest.catalog_id,
                    "path": f"/catalog_manifests/{index}",
                },
            )
    calculation = _calculation_project(project, scenarios)
    return ResolvedProjectCatalogs(
        source_project=project,
        calculation_project=calculation,
        trace=tuple(sorted(resolver.trace)),
    )


def resolve_project_scenario(
    project: SystemProject,
    scenario_id: str,
    registry: CatalogRegistry,
) -> ResolvedProjectCatalogs:
    """Resolve only the selected scenario and its applicable manifest pins."""
    scenario = next(
        (item for item in project.scenarios if item.scenario_id == scenario_id),
        None,
    )
    if scenario is None:
        raise ValueError(f"unknown scenario_id: {scenario_id}")
    referenced_ids = {
        reference.catalog_id for reference in record_references(scenario.system)
    }
    manifests = {item.catalog_id: item for item in project.catalog_manifests}
    for index, manifest in enumerate(project.catalog_manifests):
        if manifest.catalog_id not in referenced_ids:
            continue
        try:
            registry.verify_manifest(manifest)
        except CatalogResolutionError as exc:
            raise _with_path(exc, f"/catalog_manifests/{index}") from exc

    resolver = _ProjectResolver(registry, manifests)
    try:
        resolved_scenario = resolver.scenario(scenario)
    except CatalogResolutionError:
        raise
    except ValueError as exc:
        raise CatalogResolutionError(
            "CAT_RESOLVED_PROJECT_INVALID",
            "resolved catalog data is incompatible with the project",
            context={"error_type": type(exc).__name__, "detail": str(exc)},
        ) from exc
    return ResolvedProjectCatalogs(
        source_project=project,
        calculation_project=_calculation_project(project, (resolved_scenario,)),
        trace=tuple(sorted(resolver.trace)),
    )


class _ProjectResolver:
    def __init__(
        self,
        registry: CatalogRegistry,
        manifests: dict[str, CatalogManifestReference],
    ) -> None:
        self.registry = registry
        self.manifests = manifests
        self.trace: list[CatalogResolutionTraceEntry] = []

    def scenario(self, scenario: Scenario) -> Scenario:
        prefix = f"/scenarios/{scenario.scenario_id}/system"
        system = self.system(scenario.system, prefix)
        return scenario.model_copy(update={"system": system})

    def system(self, system: SystemDefinition, prefix: str) -> SystemDefinition:
        nodes = tuple(self.node(item, prefix) for item in system.nodes)
        paths = tuple(self.path(item, prefix) for item in system.thermal_paths)
        cables = tuple(self.cable(item, prefix) for item in system.cable_assemblies)
        return system.model_copy(
            update={
                "nodes": nodes,
                "thermal_paths": paths,
                "cable_assemblies": cables,
            }
        )

    def node(self, node: ThermalNode, prefix: str) -> ThermalNode:
        selection = node.capacity
        if selection is None or not isinstance(selection.record, RecordReference):
            return node
        path = f"{prefix}/nodes/{node.node_id}/capacity/record"
        record = self.record(selection.record, InlineCapacityRecord, path)
        return node.model_copy(
            update={"capacity": selection.model_copy(update={"record": record})}
        )

    def path(self, path: ThermalPath, prefix: str) -> ThermalPath:
        if isinstance(path, ConductiveSupport) and isinstance(
            path.material, RecordReference
        ):
            source_path = f"{prefix}/thermal_paths/{path.path_id}/material"
            material = self.record(path.material, InlineMaterialRecord, source_path)
            return path.model_copy(update={"material": material})
        if isinstance(path, RadiationEnclosure) and isinstance(
            path.evidence, RecordReference
        ):
            source_path = f"{prefix}/thermal_paths/{path.path_id}/evidence"
            evidence = self.record(path.evidence, InlineRadiationRecord, source_path)
            return path.model_copy(update={"evidence": evidence})
        return path

    def cable(self, cable: CableAssembly, prefix: str) -> CableAssembly:
        source_path = f"{prefix}/cable_assemblies/{cable.cable_id}/construction"
        construction = cable.construction
        if isinstance(construction, RecordReference):
            construction = self.record(construction, InlineCableRecord, source_path)
        constituents = tuple(
            self.constituent(item, source_path) for item in construction.constituents
        )
        if constituents != construction.constituents:
            construction = construction.model_copy(
                update={"constituents": constituents}
            )
        if construction is cable.construction:
            return cable
        return cable.model_copy(update={"construction": construction})

    def constituent(
        self, constituent: CableConstituent, prefix: str
    ) -> CableConstituent:
        material = constituent.material
        if not isinstance(material, RecordReference):
            return constituent
        path = f"{prefix}/constituents/{constituent.constituent_id}/material"
        resolved = self.record(material, InlineMaterialRecord, path)
        return constituent.model_copy(update={"material": resolved})

    def record(
        self,
        reference: RecordReference,
        expected_type: type[_RecordT],
        path: str,
    ) -> _RecordT:
        manifest = self.manifests.get(reference.catalog_id)
        if manifest is None:
            raise CatalogResolutionError(
                "CAT_MANIFEST_MISSING",
                "record reference has no declared catalog manifest",
                context={"catalog_id": reference.catalog_id, "path": path},
            )
        try:
            record = self.registry.resolve(manifest, reference, expected_type)
        except CatalogResolutionError as exc:
            raise _with_path(exc, path) from exc
        self.trace.append(
            CatalogResolutionTraceEntry(
                path=path,
                catalog_id=manifest.catalog_id,
                catalog_version=manifest.catalog_version,
                catalog_content_hash=manifest.content_hash,
                record_id=reference.record_id,
                record_version=reference.record_version,
                record_type=_record_type(record),
            )
        )
        return record


def _calculation_project(
    source: SystemProject,
    scenarios: tuple[Scenario, ...],
) -> SystemProject:
    """Retain verified manifest pins after their editable references are expanded."""
    return SystemProject.model_construct(
        schema_version=source.schema_version,
        project_id=source.project_id,
        metadata=source.metadata,
        catalog_manifests=source.catalog_manifests,
        scenarios=scenarios,
        model_policy=source.model_policy,
        migration_history=source.migration_history,
        display_preferences=source.display_preferences,
        extensions=source.extensions,
    )


def _with_path(error: CatalogResolutionError, path: str) -> CatalogResolutionError:
    context = dict(error.context)
    context["path"] = path
    return CatalogResolutionError(error.code, str(error), context=context)


def _record_type(record: object) -> str:
    if isinstance(record, InlineMaterialRecord):
        return "material"
    if isinstance(record, InlineCapacityRecord):
        return "capacity"
    if isinstance(record, InlineRadiationRecord):
        return "radiation"
    return "cable"
