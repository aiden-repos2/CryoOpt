"""Deeply immutable containers for persisted JSON-shaped values."""

from collections.abc import Iterable, Iterator, Mapping, Sequence
from types import MappingProxyType
from typing import Any, Never, TypeVar, cast, overload

_Key = TypeVar("_Key")
_Value = TypeVar("_Value")


class FrozenDict(Mapping[_Key, _Value]):
    """A read-only mapping backed by an inaccessible copied dictionary."""

    __slots__ = ("_data",)
    _data: Mapping[_Key, _Value]

    def __init__(
        self,
        values: Mapping[_Key, _Value] | Iterable[tuple[_Key, _Value]] = (),
    ) -> None:
        if hasattr(self, "_data"):
            raise TypeError("frozen mapping cannot be reinitialized")
        copied = {
            key: cast(_Value, deep_freeze(value)) for key, value in dict(values).items()
        }
        object.__setattr__(self, "_data", MappingProxyType(copied))

    def __getitem__(self, key: _Key) -> _Value:
        return self._data[key]

    def __iter__(self) -> Iterator[_Key]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __repr__(self) -> str:
        return f"FrozenDict({dict(self._data)!r})"

    def __setattr__(self, name: str, value: object) -> Never:
        raise TypeError("frozen mapping cannot be mutated")

    def __delattr__(self, name: str) -> Never:
        raise TypeError("frozen mapping cannot be mutated")

    def __setitem__(self, key: _Key, value: _Value) -> Never:
        raise TypeError("frozen mapping cannot be mutated")

    def __delitem__(self, key: _Key) -> Never:
        raise TypeError("frozen mapping cannot be mutated")

    def __copy__(self) -> "FrozenDict[_Key, _Value]":
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> "FrozenDict[_Key, _Value]":
        return self


class FrozenList(Sequence[_Value]):
    """A tuple-backed sequence that retains a JSON-array serializer."""

    __slots__ = ("_values",)
    _values: tuple[_Value, ...]

    def __init__(self, values: Iterable[_Value] = ()) -> None:
        if hasattr(self, "_values"):
            raise TypeError("frozen sequence cannot be reinitialized")
        object.__setattr__(
            self,
            "_values",
            tuple(cast(_Value, deep_freeze(value)) for value in values),
        )

    @overload
    def __getitem__(self, index: int) -> _Value: ...

    @overload
    def __getitem__(self, index: slice) -> tuple[_Value, ...]: ...

    def __getitem__(self, index: int | slice) -> _Value | tuple[_Value, ...]:
        return self._values[index]

    def __len__(self) -> int:
        return len(self._values)

    def __repr__(self) -> str:
        return f"FrozenList({self._values!r})"

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Sequence) and not isinstance(other, (str, bytes)):
            return self._values == tuple(other)
        return False

    def __setattr__(self, name: str, value: object) -> Never:
        raise TypeError("frozen sequence cannot be mutated")

    def __delattr__(self, name: str) -> Never:
        raise TypeError("frozen sequence cannot be mutated")

    def append(self, value: _Value) -> Never:
        raise TypeError("frozen sequence cannot be mutated")

    def __copy__(self) -> "FrozenList[_Value]":
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> "FrozenList[_Value]":
        return self


def deep_freeze(value: object) -> object:
    """Recursively copy mutable containers into immutable equivalents."""
    if isinstance(value, (FrozenDict, FrozenList)):
        return value
    if isinstance(value, Mapping):
        return FrozenDict(
            (key, deep_freeze(item)) for key, item in value.items()
        )
    if isinstance(value, list):
        return FrozenList(deep_freeze(item) for item in value)
    if isinstance(value, tuple):
        return tuple(deep_freeze(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(deep_freeze(item) for item in value)
    return value


def deep_thaw(value: object) -> object:
    """Return ordinary containers for Pydantic's JSON serializer."""
    if isinstance(value, Mapping):
        return {key: deep_thaw(item) for key, item in value.items()}
    if isinstance(value, (FrozenList, list, tuple)):
        return [deep_thaw(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return [deep_thaw(item) for item in value]
    return value
