"""Stable identifier constraints for persisted contracts."""

from typing import Annotated

from pydantic import StringConstraints

Identifier = Annotated[
    str,
    StringConstraints(
        min_length=1,
        max_length=128,
        pattern=r"^[a-z0-9](?:[a-z0-9_.-]*[a-z0-9])?$",
    ),
]

ModelId = Annotated[
    str,
    StringConstraints(pattern=r"^SM-[A-Z]{3}-[0-9]{3}$"),
]

PolicyId = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Z][A-Z0-9]*-[0-9]{3}$"),
]

EvidenceId = Annotated[
    str,
    StringConstraints(
        min_length=3,
        max_length=96,
        pattern=r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+$",
    ),
]

Version = Annotated[
    str,
    StringConstraints(min_length=1, max_length=64, pattern=r"^[0-9A-Za-z_.+-]+$"),
]

Sha256Digest = Annotated[
    str,
    StringConstraints(pattern=r"^sha256:[0-9a-f]{64}$"),
]

ExtensionKey = Annotated[
    str,
    StringConstraints(
        min_length=3,
        max_length=128,
        pattern=r"^[a-z0-9]+(?:[.-][a-z0-9-]+)+$",
    ),
]


def duplicate_values(values: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    """Return repeated identifiers in deterministic order."""
    seen: set[str] = set()
    duplicates: set[str] = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    return tuple(sorted(duplicates))
