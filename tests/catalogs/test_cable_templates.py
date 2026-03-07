from dataclasses import FrozenInstanceError, fields, is_dataclass
from typing import Any, cast

import pytest

from cryoopt.catalogs import (
    BUILTIN_CABLE_TEMPLATES,
    FLEXIBLE_COAX,
    SEMI_RIGID_COAX,
    SINGLE_WIRE,
    TWISTED_PAIR,
    CableConstituentProperty,
    get_cable_template,
)
from cryoopt.contracts.cables import InlineCableRecord


def _quantity(value: float, unit: str) -> dict[str, float | str]:
    return {"value": value, "unit": unit}


def _material() -> dict[str, object]:
    return {
        "source_kind": "inline",
        "record_id": "research-material",
        "record_version": "1.0.0",
        "origin_note": "Researcher-supplied material properties.",
        "source_conditions": ("researcher-specified applicability",),
        "subject": "Research material",
        "conductivity_model": {
            "model_kind": "constant",
            "conductivity": _quantity(0.1, "W/(m*K)"),
            "temperature_domain": {
                "minimum": _quantity(1.0, "K"),
                "maximum": _quantity(300.0, "K"),
            },
        },
    }


def test_builtin_templates_are_stable_and_parameter_free() -> None:
    assert tuple(template.template_id for template in BUILTIN_CABLE_TEMPLATES) == (
        "single-wire",
        "twisted-pair",
        "semi-rigid-coax",
        "flexible-coax",
        "custom-composite",
    )
    assert all(not _contains_number(item) for item in BUILTIN_CABLE_TEMPLATES)


def test_templates_require_explicit_thermal_properties() -> None:
    expected = {
        CableConstituentProperty.CROSS_SECTION,
        CableConstituentProperty.MATERIAL,
    }
    for template in BUILTIN_CABLE_TEMPLATES:
        for constituent in template.required_constituents:
            assert set(constituent.required_properties) == expected
            assert constituent.optional_properties == (
                CableConstituentProperty.DENSITY,
            )


def test_common_constructions_have_explicit_constituent_slots() -> None:
    assert {item.slot_id for item in SINGLE_WIRE.required_constituents} == {"conductor"}
    assert {item.slot_id for item in TWISTED_PAIR.required_constituents} == {
        "conductor-a",
        "conductor-b",
    }
    assert {item.slot_id for item in SEMI_RIGID_COAX.required_constituents} == {
        "center",
        "dielectric",
        "outer",
    }
    assert {item.slot_id for item in FLEXIBLE_COAX.required_constituents} == {
        "center",
        "dielectric",
        "shield",
    }


def test_templates_are_immutable_and_resolve_by_stable_id() -> None:
    assert get_cable_template("semi-rigid-coax") is SEMI_RIGID_COAX
    with pytest.raises(KeyError):
        get_cable_template("ut-085")
    with pytest.raises(FrozenInstanceError):
        SINGLE_WIRE.display_name = "changed"  # type: ignore[misc]


def test_inline_record_remains_the_custom_numerical_path() -> None:
    custom = InlineCableRecord.model_validate(
        {
            "record_id": "research-cable",
            "record_version": "1.0.0",
            "origin_note": "Researcher-supplied cable construction.",
            "source_conditions": ("researcher-specified applicability",),
            "subject": "Custom cable",
            "constituents": (
                {
                    "constituent_id": "conductor",
                    "cross_section": _quantity(0.01, "mm^2"),
                    "material": _material(),
                    "density": _quantity(8.0, "g/cm^3"),
                },
            ),
        }
    )
    assert custom.constituents[0].cross_section.to_si("m^2") == pytest.approx(1e-8)


def _contains_number(value: object) -> bool:
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, tuple):
        return any(_contains_number(item) for item in value)
    if not is_dataclass(value) or isinstance(value, type):
        return False
    for field in fields(cast(Any, value)):
        item = getattr(value, field.name)
        if _contains_number(item):
            return True
    return False
