"""Record when and where a scenario diff was calculated."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from cryoopt.application.runtime_environment import current_environment
from cryoopt.contracts.run import RunEnvironment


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
    return DiffContext(
        diff_id=f"diff-{uuid.uuid4().hex}",
        created_at_utc=datetime.now(UTC),
        environment=current_environment(),
    )


__all__ = ["DiffContext", "default_diff_context"]
