"""Volatile execution metadata kept outside scientific calculations."""

import locale
import platform
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version

from cryoopt.contracts.run import RunEnvironment

_RUNTIME_DEPENDENCIES = ("pint", "pydantic", "scipy")


@dataclass(frozen=True, slots=True)
class RunContext:
    run_id: str
    created_at_utc: datetime
    environment: RunEnvironment
    build_id: str | None = None


def default_run_context() -> RunContext:
    dependencies = tuple(
        sorted(f"{name}=={version(name)}" for name in _RUNTIME_DEPENDENCIES)
    )
    return RunContext(
        run_id=f"run-{uuid.uuid4().hex}",
        created_at_utc=datetime.now(UTC),
        environment=RunEnvironment(
            python_version=platform.python_version(),
            platform=platform.platform(),
            dependencies=dependencies,
            locale=locale.getlocale()[0],
        ),
    )


__all__ = ["RunContext", "default_run_context"]
