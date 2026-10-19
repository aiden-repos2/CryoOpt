"""Complete scenario-system contract and topology validation."""

from itertools import pairwise

from pydantic import Field, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.cables import CableAssembly, InlineCableRecord
from cryoopt.contracts.capacity import CapacityBasis, InlineCapacityRecord
from cryoopt.contracts.heat_sources import (
    CountedEmpiricalHeatSource,
    DcI2RSource,
    DcViSource,
    EmpiricalHeatSource,
    FixedHeatSource,
    HeatSource,
    MeasuredRealPowerSource,
)
from cryoopt.contracts.identifiers import duplicate_values
from cryoopt.contracts.material_records import (
    InlineMaterialRecord,
    conductivity_domain_contains,
)
from cryoopt.contracts.thermal_nodes import NodeRole, ThermalNode
from cryoopt.contracts.thermal_paths import (
    ConductiveSupport,
    InlineRadiationRecord,
    RadiationEnclosure,
    ThermalPath,
)
from cryoopt.validation_limits import (
    MAX_COMPONENTS_PER_SCENARIO,
    MAX_NODES_PER_SCENARIO,
)


class SystemDefinition(FrozenContract):
    nodes: tuple[ThermalNode, ...] = Field(
        min_length=2, max_length=MAX_NODES_PER_SCENARIO
    )
    thermal_paths: tuple[ThermalPath, ...] = ()
    cable_assemblies: tuple[CableAssembly, ...] = ()
    heat_sources: tuple[HeatSource, ...] = ()

    @model_validator(mode="after")
    def validate_topology(self) -> "SystemDefinition":
        component_count = (
            len(self.thermal_paths)
            + len(self.cable_assemblies)
            + len(self.heat_sources)
        )
        if component_count > MAX_COMPONENTS_PER_SCENARIO:
            raise ValueError("scenario exceeds the component limit")
        node_by_id = {node.node_id: node for node in self.nodes}
        self._validate_unique_ids(node_by_id)
        self._validate_node_roles()
        self._validate_paths(node_by_id)
        self._validate_cables(node_by_id)
        self._validate_sources(node_by_id)
        self._validate_capacity_accounting()
        return self

    def _validate_unique_ids(self, node_by_id: dict[str, ThermalNode]) -> None:
        duplicates = duplicate_values(tuple(node.node_id for node in self.nodes))
        if duplicates:
            raise ValueError(f"duplicate node IDs: {', '.join(duplicates)}")
        owners = [path.path_id for path in self.thermal_paths]
        owners += [cable.cable_id for cable in self.cable_assemblies]
        owners += [source.source_id for source in self.heat_sources]
        duplicates = duplicate_values(tuple(owners))
        if duplicates or any(owner in node_by_id for owner in owners):
            raise ValueError("component owner IDs must be globally unique")

    def _validate_node_roles(self) -> None:
        roles = {node.role for node in self.nodes}
        if NodeRole.BOUNDARY_RESERVOIR not in roles:
            raise ValueError("system requires at least one boundary reservoir")
        if NodeRole.REFRIGERATED_STAGE not in roles:
            raise ValueError("system requires at least one refrigerated stage")

    def _validate_paths(self, node_by_id: dict[str, ThermalNode]) -> None:
        radiation_enclosures: set[str] = set()
        radiation_surfaces: set[str] = set()
        for path in self.thermal_paths:
            if path.node_a == path.node_b:
                raise ValueError(f"path {path.path_id} must connect distinct nodes")
            if path.node_a not in node_by_id or path.node_b not in node_by_id:
                raise ValueError(f"path {path.path_id} references an unknown node")
            temp_a = node_by_id[path.node_a].temperature.to_temperature_k()
            temp_b = node_by_id[path.node_b].temperature.to_temperature_k()
            if temp_a == temp_b:
                raise ValueError(
                    f"path {path.path_id} endpoints cannot have equal temperature"
                )
            minimum_k, maximum_k = sorted((temp_a, temp_b))
            if (
                isinstance(path, ConductiveSupport)
                and isinstance(path.material, InlineMaterialRecord)
                and not conductivity_domain_contains(
                    path.material, minimum_k, maximum_k
                )
            ):
                raise ValueError(f"path {path.path_id} is outside its material domain")
            if (
                isinstance(path, RadiationEnclosure)
                and isinstance(path.evidence, InlineRadiationRecord)
                and not (
                    path.evidence.temperature_domain.contains_k(minimum_k)
                    and path.evidence.temperature_domain.contains_k(maximum_k)
                )
            ):
                raise ValueError(f"path {path.path_id} is outside its radiation domain")
            if isinstance(path, RadiationEnclosure):
                if path.enclosure_id in radiation_enclosures:
                    raise ValueError(
                        f"radiation enclosure {path.enclosure_id} is declared twice"
                    )
                radiation_enclosures.add(path.enclosure_id)
                surface_ids = (path.surface_a.surface_id, path.surface_b.surface_id)
                if len(set(surface_ids)) != 2:
                    raise ValueError(
                        f"radiation enclosure {path.enclosure_id} must use two surfaces"
                    )
                duplicate_surfaces = radiation_surfaces.intersection(surface_ids)
                if duplicate_surfaces:
                    names = ", ".join(sorted(duplicate_surfaces))
                    raise ValueError(f"radiation surfaces declared twice: {names}")
                radiation_surfaces.update(surface_ids)

    def _validate_cables(self, node_by_id: dict[str, ThermalNode]) -> None:
        for cable in self.cable_assemblies:
            unknown = [
                anchor.node_id
                for anchor in cable.anchors
                if anchor.node_id not in node_by_id
            ]
            if unknown:
                raise ValueError(f"cable {cable.cable_id} references an unknown node")
            temperatures = [
                node_by_id[a.node_id].temperature.to_temperature_k()
                for a in cable.anchors
            ]
            if any(right >= left for left, right in pairwise(temperatures)):
                raise ValueError(
                    f"cable {cable.cable_id} temperatures must descend strictly"
                )
            self._validate_cable_material_domains(cable, temperatures)

    def _validate_cable_material_domains(
        self, cable: CableAssembly, temperatures: list[float]
    ) -> None:
        if not isinstance(cable.construction, InlineCableRecord):
            return
        minimum_k, maximum_k = min(temperatures), max(temperatures)
        for constituent in cable.construction.constituents:
            material = constituent.material
            if isinstance(material, InlineMaterialRecord) and not (
                conductivity_domain_contains(material, minimum_k, maximum_k)
            ):
                raise ValueError(
                    f"cable {cable.cable_id} is outside a constituent material domain"
                )

    def _validate_sources(self, node_by_id: dict[str, ThermalNode]) -> None:
        for source in self.heat_sources:
            stage_ids: tuple[str, ...]
            if isinstance(
                source,
                (FixedHeatSource, EmpiricalHeatSource, CountedEmpiricalHeatSource),
            ):
                stage_ids = (source.receiving_stage_id,)
            elif isinstance(source, (DcI2RSource, DcViSource, MeasuredRealPowerSource)):
                stage_ids = tuple(item.stage_id for item in source.deposition)
            else:
                stage_ids = ()
            for stage_id in stage_ids:
                node = node_by_id.get(stage_id)
                if node is None or node.role is not NodeRole.REFRIGERATED_STAGE:
                    raise ValueError(
                        f"source {source.source_id} must deposit on refrigerated stages"
                    )

    def _validate_capacity_accounting(self) -> None:
        for node in self.nodes:
            selection = node.capacity
            if selection is None or not isinstance(
                selection.record, InlineCapacityRecord
            ):
                continue
            if (
                selection.record.capacity_basis
                is not CapacityBasis.INCREMENTAL_EXTERNAL_LOAD
            ):
                continue
            expected = self._owners_at_stage(node.node_id)
            if set(selection.contribution_accounting) != expected:
                raise ValueError(
                    f"stage {node.node_id} must classify every contribution "
                    "owner exactly once"
                )

    def _owners_at_stage(self, stage_id: str) -> set[str]:
        owners = {
            p.path_id for p in self.thermal_paths if stage_id in (p.node_a, p.node_b)
        }
        owners |= {
            c.cable_id
            for c in self.cable_assemblies
            if any(a.node_id == stage_id for a in c.anchors)
        }
        for source in self.heat_sources:
            if (
                isinstance(
                    source,
                    (FixedHeatSource, EmpiricalHeatSource, CountedEmpiricalHeatSource),
                )
                and source.receiving_stage_id == stage_id
            ) or (
                isinstance(source, (DcI2RSource, DcViSource, MeasuredRealPowerSource))
                and any(item.stage_id == stage_id for item in source.deposition)
            ):
                owners.add(source.source_id)
        return owners
