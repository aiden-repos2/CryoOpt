"""Model-version selections implied by one system contract."""

from collections.abc import Iterator

from cryoopt.contracts.identifiers import ModelId, Version
from cryoopt.contracts.system import SystemDefinition

SYSTEM_MODEL_IDS: frozenset[ModelId] = frozenset(
    {"SM-NET-001", "SM-BAL-001"}
)


def selected_model_versions(
    system: SystemDefinition,
) -> Iterator[tuple[ModelId, Version]]:
    for node in system.nodes:
        if node.capacity is not None:
            yield node.capacity.model_id, node.capacity.model_version
    for path in system.thermal_paths:
        yield path.model_id, path.model_version
    for cable in system.cable_assemblies:
        yield cable.model_id, cable.model_version
    for source in system.heat_sources:
        yield source.model_id, source.model_version
