"""Build persisted reproducibility evidence from two sealed runs."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryoopt.analysis.reproducibility import compare_run_reproducibility
from cryoopt.contracts.reproducibility import (
    ReproducedRunReference,
    ReproducibilityReport,
    ReproducibilityTolerancePolicy,
)
from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.reproducibility_json import seal_reproducibility_report
from cryoopt.io.run_json import (
    RunJsonError,
    analysis_run_json,
    load_analysis_run,
    read_run_bytes,
)
from cryoopt.version import DOCUMENT_HASH_POLICY

_EMPTY_HASH = "sha256:" + "0" * 64


class ReproducibilityInputError(ValueError):
    """An object input is not a sealed internally consistent run."""


@dataclass(frozen=True, slots=True)
class ReproducibilityContext:
    report_id: str
    created_at_utc: datetime

    def __post_init__(self) -> None:
        if self.created_at_utc.utcoffset() != UTC.utcoffset(self.created_at_utc):
            raise ValueError("reproducibility context timestamp must use UTC")


def default_reproducibility_context() -> ReproducibilityContext:
    return ReproducibilityContext(
        report_id=f"reproducibility-{uuid.uuid4().hex}",
        created_at_utc=datetime.now(UTC),
    )


def compare_run_objects(
    baseline: AnalysisRun,
    candidate: AnalysisRun,
    *,
    tolerance_policy: ReproducibilityTolerancePolicy,
    context: ReproducibilityContext | None = None,
) -> ReproducibilityReport:
    _verify_object_input(baseline, "baseline")
    _verify_object_input(candidate, "candidate")
    return _compare_verified_runs(
        baseline, candidate, tolerance_policy=tolerance_policy, context=context
    )


def compare_run_bytes(
    baseline_data: bytes,
    candidate_data: bytes,
    *,
    tolerance_policy: ReproducibilityTolerancePolicy,
    context: ReproducibilityContext | None = None,
) -> ReproducibilityReport:
    return _compare_verified_runs(
        load_analysis_run(baseline_data),
        load_analysis_run(candidate_data),
        tolerance_policy=tolerance_policy,
        context=context,
    )


def compare_run_files(
    baseline_path: str | Path,
    candidate_path: str | Path,
    *,
    tolerance_policy: ReproducibilityTolerancePolicy,
    context: ReproducibilityContext | None = None,
) -> ReproducibilityReport:
    return compare_run_bytes(
        read_run_bytes(baseline_path),
        read_run_bytes(candidate_path),
        tolerance_policy=tolerance_policy,
        context=context,
    )


def _compare_verified_runs(
    baseline: AnalysisRun,
    candidate: AnalysisRun,
    *,
    tolerance_policy: ReproducibilityTolerancePolicy,
    context: ReproducibilityContext | None,
) -> ReproducibilityReport:
    evaluation = compare_run_reproducibility(baseline, candidate, tolerance_policy)
    actual_context = context or default_reproducibility_context()
    draft = ReproducibilityReport(
        report_id=actual_context.report_id,
        created_at_utc=actual_context.created_at_utc,
        baseline=_reference(baseline),
        candidate=_reference(candidate),
        tolerance_policy=tolerance_policy,
        status=evaluation.status,
        observations=evaluation.observations,
        compatibility_mismatches=evaluation.compatibility_mismatches,
        nonnumeric_mismatches=evaluation.nonnumeric_mismatches,
        artifact_hash_policy=DOCUMENT_HASH_POLICY,
        artifact_hash=_EMPTY_HASH,
    )
    return seal_reproducibility_report(draft)


def _reference(run: AnalysisRun) -> ReproducedRunReference:
    return ReproducedRunReference(
        run_id=run.run_id,
        artifact_hash=run.checksum,
        project_id=run.input.project_id,
        scenario_id=run.input.scenario_id,
        project_fingerprint=run.input.project_fingerprint,
        scenario_fingerprint=run.input.input_fingerprint,
        result_fingerprint=run.result_fingerprint,
        result_fingerprint_policy=run.result_fingerprint_policy,
        engine=run.engine,
        environment=run.environment,
    )


def _verify_object_input(run: AnalysisRun, label: str) -> None:
    try:
        analysis_run_json(run, indent=None)
    except RunJsonError as exc:
        raise ReproducibilityInputError(
            f"{label} reproducibility input is not a valid sealed run"
        ) from exc


__all__ = [
    "ReproducibilityContext",
    "ReproducibilityInputError",
    "compare_run_bytes",
    "compare_run_files",
    "compare_run_objects",
    "default_reproducibility_context",
]
