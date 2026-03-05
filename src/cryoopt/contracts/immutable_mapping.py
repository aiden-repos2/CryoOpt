"""Pydantic adapter for the immutable mapping foundation type."""

from collections.abc import Mapping
from typing import Annotated, Any, cast

from pydantic import AfterValidator, PlainSerializer

from cryoopt.immutable import FrozenDict, deep_thaw


def _freeze_mapping(value: Mapping[Any, Any]) -> FrozenDict[Any, Any]:
    return value if isinstance(value, FrozenDict) else FrozenDict(value)


def _serialize_mapping(value: Mapping[Any, Any]) -> dict[Any, Any]:
    return cast(dict[Any, Any], deep_thaw(value))


type FrozenMapping[K, V] = Annotated[
    Mapping[K, V],
    AfterValidator(_freeze_mapping),
    PlainSerializer(_serialize_mapping, return_type=dict[Any, Any]),
]
