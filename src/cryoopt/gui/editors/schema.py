"""Presentation-only navigation of the published project JSON Schema."""

import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, cast

from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.gui.editors.draft_values import MISSING, Draft, DraftPath, value_at
from cryoopt.json_types import JsonValue

type Schema = dict[str, Any]


@dataclass(frozen=True)
class TypeChoice:
    label: str
    schema: Schema
    tag: tuple[str, str] | None = None
    prompt_value: bool = False


class ProjectSchema:
    def __init__(self, version: int = 1) -> None:
        if version not in (1, 2):
            raise ValueError("unsupported project schema version")
        self.version = version
        contract = SystemProject if version == 1 else SystemProjectV2
        self.root = contract.model_json_schema()

    def dereference(self, schema: Schema) -> Schema:
        if "$ref" not in schema:
            return schema
        name = str(schema["$ref"]).removeprefix("#/$defs/")
        return {
            **self.root["$defs"][name],
            **{k: v for k, v in schema.items() if k != "$ref"},
        }

    def resolve(self, schema: Schema, value: object = MISSING) -> Schema:
        schema = self.dereference(schema)
        if "anyOf" in schema:
            branches = [item for item in schema["anyOf"] if item.get("type") != "null"]
            if len(branches) == 1:
                return {
                    **self.resolve(branches[0], value),
                    **{k: v for k, v in schema.items() if k != "anyOf"},
                }
        discriminator = schema.get("discriminator", {})
        key = discriminator.get("propertyName")
        if isinstance(value, dict) and key in value:
            reference = discriminator.get("mapping", {}).get(value[key])
            if reference is not None:
                return self.dereference({"$ref": reference})
        return schema

    def choices(self, schema: Schema) -> tuple[TypeChoice, ...]:
        schema = self.resolve(schema)
        discriminator = schema.get("discriminator", {})
        if discriminator:
            key = discriminator["propertyName"]
            return tuple(
                TypeChoice(
                    label.replace("_", " "),
                    self.dereference({"$ref": ref}),
                    (key, label),
                )
                for label, ref in discriminator["mapping"].items()
            )
        if not schema:
            return tuple(
                TypeChoice(
                    label, {"type": kind}, prompt_value=kind in {"number", "boolean"}
                )
                for label, kind in (
                    ("Object", "object"),
                    ("List", "array"),
                    ("Text", "string"),
                    ("Number", "number"),
                    ("Boolean", "boolean"),
                    ("Null", "null"),
                )
            )
        return (
            TypeChoice(str(schema.get("title", schema.get("type", "Value"))), schema),
        )

    def field(self, schema: Schema, name: str, value: object = MISSING) -> Schema:
        schema = self.resolve(schema, value)
        if name in schema.get("properties", {}):
            return cast(Schema, schema["properties"][name])
        matching: Schema = {}
        for pattern, field in schema.get("patternProperties", {}).items():
            if re.search(pattern, name):
                matching.update(field)
        if matching:
            return matching
        additional = schema.get("additionalProperties", {})
        return additional if isinstance(additional, dict) else {}

    def at(self, document: Draft, path: DraftPath) -> Schema:
        schema = self.root
        current: object = document
        for part in path:
            resolved = self.resolve(schema, current)
            schema = (
                resolved.get("items", {})
                if isinstance(part, int)
                else self.field(resolved, part, current)
            )
            current = value_at(cast(JsonValue, current), (part,))
        return schema

    def diagnostic_path(
        self, document: Draft, parts: tuple[str, ...]
    ) -> tuple[DraftPath, bool]:
        path: DraftPath = ()
        schema = self.root
        current: object = document
        for part in parts:
            unresolved = self.dereference(schema)
            while "anyOf" in unresolved:
                branches = [
                    item for item in unresolved["anyOf"] if item.get("type") != "null"
                ]
                if len(branches) != 1:
                    break
                unresolved = self.dereference(branches[0])
            tag = unresolved.get("discriminator", {}).get("propertyName")
            if (
                isinstance(current, dict)
                and part not in current
                and tag
                and current.get(tag) == part
            ):
                schema = self.resolve(schema, current)
                continue
            resolved = self.resolve(schema, current)
            if (
                isinstance(current, list)
                and part.isdecimal()
                and str(int(part)) == part
            ):
                index = int(part)
                if index >= len(current):
                    return path, False
                path += (index,)
                schema, current = resolved.get("items", {}), current[index]
            elif isinstance(current, dict) and (
                part in current or part in resolved.get("properties", {})
            ):
                path += (part,)
                schema, current = (
                    self.field(resolved, part, current),
                    current.get(part, MISSING),
                )
            else:
                return path, False
        return path, True


def initial_value(choice: TypeChoice) -> JsonValue:
    schema = choice.schema
    if choice.tag is not None:
        return {choice.tag[0]: choice.tag[1]}
    if "const" in schema:
        return cast(JsonValue, deepcopy(schema["const"]))
    kind = schema.get("type")
    if kind == "object":
        return {}
    if kind == "array":
        return []
    if kind == "null":
        return None
    return ""


def field_hint(schema: Schema, required: bool) -> str:
    hints = ["Required" if required else "Optional"]
    if "default" in schema:
        hints.append(f"Schema default (not applied): {schema['default']!r}")
    for key in (
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "minItems",
        "maxItems",
        "minLength",
        "maxLength",
        "format",
    ):
        if key in schema:
            hints.append(f"{key}: {schema[key]}")
    return "; ".join(hints)
