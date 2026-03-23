"""Deeply immutable canonical SI project snapshot."""

from dataclasses import dataclass

type CanonicalScalar = bool | int | float | str | None
type CanonicalValue = CanonicalScalar | tuple[CanonicalValue, ...] | CanonicalObject


@dataclass(frozen=True, slots=True)
class CanonicalObject:
    items: tuple[tuple[str, CanonicalValue], ...]


@dataclass(frozen=True, slots=True)
class NormalizedProject:
    project_id: str
    scientific_content: CanonicalObject


@dataclass(frozen=True, slots=True)
class NormalizedScenario:
    project_id: str
    scenario_id: str
    scientific_content: CanonicalObject
