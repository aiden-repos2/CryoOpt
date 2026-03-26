"""Record when and where a scenario diff was calculated."""

import locale
import platform
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version

from cryoopt.contracts.run import RunEnvironment

_RUNTIME_DEPENDENCIES = ("pint", "pydantic", "scipy")


@dataclass(frozen=True, slots=True)
class DiffContext:
    diff_id: str
    created_at_utc: datetime
    environment: RunEnvironment
    build_id: str | None = None

    def __post_init__(self) -> None:
        if self.created_at_utc.utcoffset() != UTC.utcoffset(self.created_at_utc):
            raise ValueError("scenario diff timestamp must use UTC")


def default_diff_context() -> DiffContext:
    dependencies = tuple(
        sorted(f"{name}=={version(name)}" for name in _RUNTIME_DEPENDENCIES)
    )
    return DiffContext(
        diff_id=f"diff-{uuid.uuid4().hex}",
        created_at_utc=datetime.now(UTC),
        environment=RunEnvironment(
            python_version=platform.python_version(),
            platform=platform.platform(),
            dependencies=dependencies,
            locale=locale.getlocale()[0],
        ),
    )


__all__ = ["DiffContext", "default_diff_context"]
