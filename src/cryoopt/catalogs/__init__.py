"""Built-in, non-numerical catalog metadata."""

from cryoopt.catalogs.cable_templates import (
    BUILTIN_CABLE_TEMPLATES,
    CUSTOM_COMPOSITE,
    FLEXIBLE_COAX,
    SEMI_RIGID_COAX,
    SINGLE_WIRE,
    TWISTED_PAIR,
    CableConstituentProperty,
    CableConstituentRole,
    CableConstructionTemplate,
    ConstituentRequirement,
    get_cable_template,
)

__all__ = [
    "BUILTIN_CABLE_TEMPLATES",
    "CUSTOM_COMPOSITE",
    "FLEXIBLE_COAX",
    "SEMI_RIGID_COAX",
    "SINGLE_WIRE",
    "TWISTED_PAIR",
    "CableConstituentProperty",
    "CableConstituentRole",
    "CableConstructionTemplate",
    "ConstituentRequirement",
    "get_cable_template",
]
