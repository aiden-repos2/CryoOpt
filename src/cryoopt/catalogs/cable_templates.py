"""Parameter-free cable construction templates.

Templates describe a construction shape only. Numerical properties remain in an
``InlineCableRecord`` or a future resolved catalog record.
"""

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType


class CableConstituentRole(StrEnum):
    CONDUCTOR = "conductor"
    CENTER_CONDUCTOR = "center_conductor"
    DIELECTRIC = "dielectric"
    OUTER_CONDUCTOR = "outer_conductor"
    SHIELD = "shield"
    INSULATION = "insulation"
    JACKET = "jacket"
    PLATING = "plating"
    LONGITUDINAL_CONSTITUENT = "longitudinal_constituent"


class CableConstituentProperty(StrEnum):
    CROSS_SECTION = "cross_section"
    MATERIAL = "material"
    DENSITY = "density"


@dataclass(frozen=True, slots=True)
class ConstituentRequirement:
    slot_id: str
    role: CableConstituentRole
    required_properties: tuple[CableConstituentProperty, ...]
    optional_properties: tuple[CableConstituentProperty, ...] = ()
    note: str = ""


@dataclass(frozen=True, slots=True)
class CableConstructionTemplate:
    template_id: str
    display_name: str
    description: str
    required_constituents: tuple[ConstituentRequirement, ...]
    optional_constituents: tuple[ConstituentRequirement, ...] = ()


_THERMAL_PROPERTIES = (
    CableConstituentProperty.CROSS_SECTION,
    CableConstituentProperty.MATERIAL,
)
_OPTIONAL_MASS_PROPERTY = (CableConstituentProperty.DENSITY,)


def _constituent(
    slot_id: str,
    role: CableConstituentRole,
    *,
    note: str = "",
) -> ConstituentRequirement:
    return ConstituentRequirement(
        slot_id=slot_id,
        role=role,
        required_properties=_THERMAL_PROPERTIES,
        optional_properties=_OPTIONAL_MASS_PROPERTY,
        note=note,
    )


SINGLE_WIRE = CableConstructionTemplate(
    template_id="single-wire",
    display_name="Single wire",
    description="One longitudinal conductor with optional insulation or coating.",
    required_constituents=(_constituent("conductor", CableConstituentRole.CONDUCTOR),),
    optional_constituents=(
        _constituent("insulation", CableConstituentRole.INSULATION),
        _constituent("plating", CableConstituentRole.PLATING),
    ),
)

TWISTED_PAIR = CableConstructionTemplate(
    template_id="twisted-pair",
    display_name="Twisted pair",
    description="Two explicit conductors with optional insulation, shield, or jacket.",
    required_constituents=(
        _constituent("conductor-a", CableConstituentRole.CONDUCTOR),
        _constituent("conductor-b", CableConstituentRole.CONDUCTOR),
    ),
    optional_constituents=(
        _constituent("insulation-a", CableConstituentRole.INSULATION),
        _constituent("insulation-b", CableConstituentRole.INSULATION),
        _constituent("shield", CableConstituentRole.SHIELD),
        _constituent("jacket", CableConstituentRole.JACKET),
    ),
)

SEMI_RIGID_COAX = CableConstructionTemplate(
    template_id="semi-rigid-coax",
    display_name="Semi-rigid coax",
    description="Coaxial center, dielectric, and solid outer-conductor construction.",
    required_constituents=(
        _constituent("center", CableConstituentRole.CENTER_CONDUCTOR),
        _constituent("dielectric", CableConstituentRole.DIELECTRIC),
        _constituent("outer", CableConstituentRole.OUTER_CONDUCTOR),
    ),
    optional_constituents=(
        _constituent("plating", CableConstituentRole.PLATING),
        _constituent("jacket", CableConstituentRole.JACKET),
    ),
)

FLEXIBLE_COAX = CableConstructionTemplate(
    template_id="flexible-coax",
    display_name="Flexible coax",
    description="Coaxial center, dielectric, and flexible shield construction.",
    required_constituents=(
        _constituent("center", CableConstituentRole.CENTER_CONDUCTOR),
        _constituent("dielectric", CableConstituentRole.DIELECTRIC),
        _constituent(
            "shield",
            CableConstituentRole.SHIELD,
            note="Supply an effective longitudinal area for braided shields.",
        ),
    ),
    optional_constituents=(
        _constituent("plating", CableConstituentRole.PLATING),
        _constituent("jacket", CableConstituentRole.JACKET),
    ),
)

CUSTOM_COMPOSITE = CableConstructionTemplate(
    template_id="custom-composite",
    display_name="Custom composite",
    description="A user-defined assembly with every longitudinal constituent explicit.",
    required_constituents=(
        _constituent(
            "constituent",
            CableConstituentRole.LONGITUDINAL_CONSTITUENT,
        ),
    ),
)

BUILTIN_CABLE_TEMPLATES = (
    SINGLE_WIRE,
    TWISTED_PAIR,
    SEMI_RIGID_COAX,
    FLEXIBLE_COAX,
    CUSTOM_COMPOSITE,
)

_TEMPLATES_BY_ID = MappingProxyType(
    {template.template_id: template for template in BUILTIN_CABLE_TEMPLATES}
)


def get_cable_template(template_id: str) -> CableConstructionTemplate:
    """Return a built-in construction template by stable ID."""
    return _TEMPLATES_BY_ID[template_id]
