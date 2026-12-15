from copy import deepcopy

import pytest

from cryoopt.gui.editors.draft_values import (
    MISSING,
    Draft,
    DraftEdit,
    apply_edit,
    display_value,
    numeric_text,
    pointer,
    pointer_parts,
    value_at,
)
from cryoopt.gui.editors.schema import ProjectSchema, initial_value
from cryoopt.gui.editors.type_choices import replacement_value


def test_builder_counts_and_named_objects() -> None:
    assert display_value([{}]) == "1 item"
    assert display_value([{}, {}]) == "2 items"
    assert display_value({"id": 1}) == "1 field"
    assert display_value({}) == "0 fields"
    assert display_value({"name": "Mixing chamber"}) == "Mixing chamber"


@pytest.mark.parametrize(
    "text", ["", "-", "1e-", "NaN", "Infinity", "1e999", " 1", "+1", "01", "1."]
)
def test_invalid_numeric_text_is_kept_verbatim(text: str) -> None:
    assert numeric_text(text) == text


@pytest.mark.parametrize(
    ("text", "expected"), [("0", 0), ("-2", -2), ("1.5", 1.5), ("1e-5", 1e-5)]
)
def test_valid_json_numeric_text_has_its_authored_number(
    text: str, expected: float
) -> None:
    assert numeric_text(text) == expected


def test_literal_edits_preserve_unknown_fields_and_do_not_overwrite_map_keys() -> None:
    draft: Draft = {"known": [1, 2], "unknown": {"a/b~c": "kept", "other": None}}
    apply_edit(draft, DraftEdit(("known",), 3, "append"))
    apply_edit(draft, DraftEdit(("known", 2), -1, "move"))
    assert draft["known"] == [1, 3, 2]
    before = deepcopy(draft)
    with pytest.raises(ValueError, match="already exists"):
        apply_edit(draft, DraftEdit(("unknown", "a/b~c"), "other", "rename"))
    assert draft == before
    apply_edit(draft, DraftEdit(("unknown", "a/b~c"), "renamed", "rename"))
    assert value_at(draft, ("unknown", "renamed")) == "kept"
    apply_edit(draft, DraftEdit(("known", 0), operation="remove"))
    assert draft["known"] == [3, 2]
    assert value_at(draft, ("absent",)) is MISSING


def test_pointer_escaping_and_verified_discriminator_navigation() -> None:
    assert pointer_parts(pointer(("a/b~c", "0"))) == ("a/b~c", "0")
    with pytest.raises(ValueError):
        pointer_parts("/bad~2escape")
    schemas = ProjectSchema()
    draft: Draft = {
        "scenarios": [
            {
                "system": {
                    "thermal_paths": [
                        {
                            "kind": "conductive_support",
                            "material": {
                                "source_kind": "inline",
                                "conductivity_model": {
                                    "model_kind": "constant",
                                    "conductivity": {"value": "-", "unit": "W/(m*K)"},
                                },
                            },
                        }
                    ]
                }
            }
        ]
    }
    actual = (
        "scenarios",
        0,
        "system",
        "thermal_paths",
        0,
        "material",
        "conductivity_model",
        "conductivity",
        "value",
    )
    diagnosed = (
        "/scenarios/0/system/thermal_paths/0/conductive_support/material/inline"
        "/conductivity_model/constant/conductivity/value"
    )
    assert schemas.diagnostic_path(draft, pointer_parts(diagnosed)) == (actual, True)
    wrong = diagnosed.replace("/inline/", "/invented/")
    assert schemas.diagnostic_path(draft, pointer_parts(wrong)) == (actual[:6], False)


def test_schema_exposes_every_definition_and_all_json_extension_types() -> None:
    schemas = ProjectSchema()
    assert len(schemas.root["properties"]) == 9
    assert {choice.schema["type"] for choice in schemas.choices({})} == {
        "object",
        "array",
        "string",
        "number",
        "boolean",
        "null",
    }
    for definition in schemas.root["$defs"].values():
        for name, field in definition.get("properties", {}).items():
            assert schemas.field(definition, name) == field
            for choice in schemas.choices(field):
                resolved = schemas.resolve(choice.schema)
                assert resolved.get("type") in {
                    "object",
                    "array",
                    "string",
                    "number",
                    "integer",
                    "boolean",
                    "null",
                    None,
                }


def test_new_objects_do_not_insert_scientific_defaults() -> None:
    schemas = ProjectSchema()
    choice = schemas.choices({"$ref": "#/$defs/CableAssembly"})[0]
    assert initial_value(choice) == {}
    choice = schemas.choices(
        schemas.root["$defs"]["SystemDefinition"]["properties"]["thermal_paths"][
            "items"
        ]
    )[0]
    assert initial_value(choice) == {"kind": "conductive_support"}
    radiation = schemas.choices(
        schemas.root["$defs"]["SystemDefinition"]["properties"]["thermal_paths"][
            "items"
        ]
    )[1]
    old: Draft = {
        "kind": "conductive_support",
        "node_a": "warm",
        "count": 7,
        "unknown": "kept until explicit switch",
    }
    replacement = replacement_value(radiation, old)
    assert isinstance(replacement, dict)
    assert replacement["node_a"] == "warm"
    assert "count" not in replacement and "unknown" not in replacement
    assert old["count"] == 7
