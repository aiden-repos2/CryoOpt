"""Pydantic adapter for the immutable mapping foundation type."""

from collections.abc import Mapping
from typing import Annotated, Any, cast

from pydantic import AfterValidator, BeforeValidator, PlainSerializer

from cryoopt.immutable import FrozenDict, FrozenList, deep_thaw


def _restore_frozen_containers(value: Any) -> Any:
    """Restore frozen JSON containers without relaxing strict input types."""
    if isinstance(value, Mapping):
        return {key: _restore_frozen_containers(item) for key, item in value.items()}
    if isinstance(value, (FrozenList, list)):
        return [_restore_frozen_containers(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_restore_frozen_containers(item) for item in value)
    return value


def _freeze_mapping(value: Mapping[Any, Any]) -> FrozenDict[Any, Any]:
    return value if isinstance(value, FrozenDict) else FrozenDict(value)


def _serialize_mapping(value: Mapping[Any, Any]) -> dict[Any, Any]:
    return cast(dict[Any, Any], deep_thaw(value))


type FrozenMapping[K, V] = Annotated[
    Mapping[K, V],
    BeforeValidator(_restore_frozen_containers),
    AfterValidator(_freeze_mapping),
    PlainSerializer(_serialize_mapping, return_type=dict[Any, Any]),
]
