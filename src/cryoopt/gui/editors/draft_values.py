"""Literal JSON edits and pointer handling without scientific normalization."""

import json
import math
import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Literal

from cryoopt.json_types import JsonValue

type DraftPath = tuple[str | int, ...]
type Draft = dict[str, JsonValue]

MISSING = object()
_NUMBER = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?\Z")


@dataclass(frozen=True)
class DraftEdit:
    path: DraftPath
    value: JsonValue = None
    operation: Literal["set", "remove", "append", "move", "rename"] = "set"
    refresh: bool = False


def apply_edit(document: Draft, edit: DraftEdit) -> None:
    if edit.operation == "set":
        set_value(document, edit.path, edit.value)
    elif edit.operation == "remove":
        remove_value(document, edit.path)
    elif edit.operation == "append":
        target = value_at(document, edit.path)
        if not isinstance(target, list):
            raise ValueError("only an array can receive an item")
        target.append(deepcopy(edit.value))
    elif edit.operation == "move":
        target, index = value_at(document, edit.path[:-1]), edit.path[-1]
        if (
            not isinstance(target, list)
            or not isinstance(index, int)
            or type(edit.value) is not int
        ):
            raise ValueError("only array items can be reordered")
        destination = index + edit.value
        if not 0 <= destination < len(target):
            raise ValueError("the destination is outside the array")
        target.insert(destination, target.pop(index))
    else:
        target, key = value_at(document, edit.path[:-1]), edit.path[-1]
        if (
            not isinstance(target, dict)
            or not isinstance(key, str)
            or not isinstance(edit.value, str)
        ):
            raise ValueError("only object fields can be renamed")
        if edit.value != key and edit.value in target:
            raise ValueError("that field already exists; nothing was overwritten")
        replacement = {
            (edit.value if name == key else name): item for name, item in target.items()
        }
        target.clear()
        target.update(replacement)


def pointer(path: DraftPath) -> str:
    return "".join(
        "/" + str(part).replace("~", "~0").replace("/", "~1") for part in path
    )


def pointer_parts(value: str) -> tuple[str, ...]:
    if not value:
        return ()
    if not value.startswith("/"):
        raise ValueError("field paths must be JSON pointers")
    if re.search(r"~(?![01])", value):
        raise ValueError("invalid JSON pointer escape")
    return tuple(
        part.replace("~1", "/").replace("~0", "~") for part in value[1:].split("/")
    )


def value_at(document: JsonValue, path: DraftPath) -> JsonValue | object:
    current: JsonValue = document
    for part in path:
        if isinstance(current, dict) and isinstance(part, str) and part in current:
            current = current[part]
            continue
        if (
            isinstance(current, list)
            and isinstance(part, int)
            and 0 <= part < len(current)
        ):
            current = current[part]
        else:
            return MISSING
    return current


def set_value(document: Draft, path: DraftPath, value: JsonValue) -> None:
    if not path:
        if not isinstance(value, dict):
            raise ValueError("the project draft must remain a JSON object")
        replacement = deepcopy(value)
        document.clear()
        document.update(replacement)
        return
    parent, key = value_at(document, path[:-1]), path[-1]
    if isinstance(parent, dict) and isinstance(key, str):
        parent[key] = deepcopy(value)
        return
    if isinstance(parent, list) and isinstance(key, int) and 0 <= key < len(parent):
        parent[key] = deepcopy(value)
    else:
        raise ValueError("the edited field no longer exists")


def remove_value(document: Draft, path: DraftPath) -> None:
    if not path:
        raise ValueError("the project root cannot be removed")
    parent, key = value_at(document, path[:-1]), path[-1]
    if isinstance(parent, dict) and isinstance(key, str):
        del parent[key]
    elif isinstance(parent, list) and isinstance(key, int):
        parent.pop(key)
    else:
        raise ValueError("the removed field no longer exists")


def numeric_text(text: str) -> str | int | float:
    """Keep incomplete or non-finite numeric input as its exact authored text."""
    if _NUMBER.fullmatch(text) is None:
        return text
    try:
        value = json.loads(text)
    except ValueError:
        return text
    if isinstance(value, int) or (isinstance(value, float) and math.isfinite(value)):
        return value
    return text


def json_kind(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    return "string"


def display_value(value: JsonValue | object) -> str:
    if value is MISSING:
        return "Not provided"
    if isinstance(value, dict):
        count = "1 field" if len(value) == 1 else f"{len(value)} fields"
        return str(value.get("name") or value.get("subject") or count)
    if isinstance(value, list):
        return "1 item" if len(value) == 1 else f"{len(value)} items"
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)
