"""Volatile execution metadata kept outside scientific calculations."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from cryoopt.application.runtime_environment import current_environment
from cryoopt.contracts.run import RunEnvironment


@dataclass(frozen=True, slots=True)
class RunContext:
    run_id: str
    created_at_utc: datetime
    environment: RunEnvironment
    build_id: str | None = None


def default_run_context() -> RunContext:
    return RunContext(
        run_id=f"run-{uuid.uuid4().hex}",
        created_at_utc=datetime.now(UTC),
        environment=current_environment(),
    )


__all__ = ["RunContext", "default_run_context"]
