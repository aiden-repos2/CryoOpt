"""Pure result of comparing compatible or incompatible sealed runs."""

from dataclasses import dataclass

from cryoopt.contracts.reproducibility import (
    ReproducibilityMismatch,
    ReproducibilityObservation,
    ReproducibilityStatus,
)


@dataclass(frozen=True, slots=True)
class ReproducibilityEvaluation:
    status: ReproducibilityStatus
    observations: tuple[ReproducibilityObservation, ...]
    compatibility_mismatches: tuple[ReproducibilityMismatch, ...]
    nonnumeric_mismatches: tuple[ReproducibilityMismatch, ...]


__all__ = ["ReproducibilityEvaluation"]
