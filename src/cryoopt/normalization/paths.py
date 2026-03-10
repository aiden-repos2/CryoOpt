"""Thermal-path contract to SI-domain mappings."""

from cryoopt.contracts.material_records import InlineMaterialRecord
from cryoopt.contracts.thermal_paths import (
    ConductiveSupport as ConductiveSupportContract,
)
from cryoopt.contracts.thermal_paths import InlineRadiationRecord
from cryoopt.contracts.thermal_paths import RadiationSurface as RadiationSurfaceContract
from cryoopt.contracts.thermal_paths import ThermalPath as ThermalPathContract
from cryoopt.domain.paths import (
    ConductiveSupport,
    RadiationEnclosure,
    RadiationSurface,
    ThermalPath,
)
from cryoopt.normalization.errors import NormalizationError
from cryoopt.normalization.records import (
    normalize_material_record,
    normalize_radiation_record,
)


def normalize_thermal_path(path: ThermalPathContract) -> ThermalPath:
    if isinstance(path, ConductiveSupportContract):
        if not isinstance(path.material, InlineMaterialRecord):
            raise NormalizationError(
                f"material record for {path.path_id} must be resolved"
            )
        node_a, node_b = sorted((path.node_a, path.node_b))
        return ConductiveSupport(
            path_id=path.path_id,
            node_a=node_a,
            node_b=node_b,
            model_id=path.model_id,
            model_version=path.model_version,
            count=int(path.count),
            length_m=path.length.to_si("m"),
            area_m2=path.area.to_si("m^2"),
            material=normalize_material_record(path.material),
        )
    if not isinstance(path.evidence, InlineRadiationRecord):
        raise NormalizationError(
            f"radiation record for {path.path_id} must be resolved"
        )
    return RadiationEnclosure(
        path_id=path.path_id,
        node_a=path.node_a,
        node_b=path.node_b,
        model_id=path.model_id,
        model_version=path.model_version,
        surface_a=_normalize_surface(path.surface_a),
        surface_b=_normalize_surface(path.surface_b),
        view_factor_a_to_b=float(path.view_factor_a_to_b),
        enclosure_id=path.enclosure_id,
        evidence=normalize_radiation_record(path.evidence),
    )


def _normalize_surface(surface: RadiationSurfaceContract) -> RadiationSurface:
    return RadiationSurface(
        surface_id=surface.surface_id,
        area_m2=surface.area.to_si("m^2"),
        emissivity=float(surface.emissivity),
    )
