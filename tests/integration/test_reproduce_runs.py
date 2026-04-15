import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from tests.reproducibility_support import sealed_run, tolerance_policy

from cryoopt.application.reproduce_runs import (
    ReproducibilityContext,
    ReproducibilityInputError,
    compare_run_bytes,
    compare_run_files,
    compare_run_objects,
)
from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.run_integrity import seal_analysis_run
from cryoopt.io.run_json import analysis_run_json, write_analysis_run

ZERO_HASH = f"sha256:{'0' * 64}"


def test_object_bytes_and_file_entry_points_produce_the_same_report(
    tmp_path: Path,
) -> None:
    baseline = sealed_run(0)
    candidate = sealed_run(1)
    policy = tolerance_policy()
    context = ReproducibilityContext(
        report_id="entry-point-parity",
        created_at_utc=datetime(2026, 8, 4, 15, tzinfo=UTC),
    )

    object_report = compare_run_objects(
        baseline, candidate, tolerance_policy=policy, context=context
    )
    bytes_report = compare_run_bytes(
        analysis_run_json(baseline, indent=None),
        analysis_run_json(candidate, indent=None),
        tolerance_policy=policy,
        context=context,
    )
    baseline_path = tmp_path / "baseline.run.json"
    candidate_path = tmp_path / "candidate.run.json"
    write_analysis_run(baseline_path, baseline)
    write_analysis_run(candidate_path, candidate)
    file_report = compare_run_files(
        baseline_path,
        candidate_path,
        tolerance_policy=policy,
        context=context,
    )

    assert object_report == bytes_report == file_report
    assert object_report.baseline.checksum == baseline.checksum
    assert object_report.candidate.checksum == candidate.checksum
    assert object_report.baseline.environment == baseline.environment


def test_object_entry_point_rejects_unsealed_or_self_contradictory_runs() -> None:
    baseline = sealed_run(0)
    candidate = sealed_run(1)
    unsealed = candidate.model_copy(update={"artifact_hash": ZERO_HASH})
    payload = json.loads(analysis_run_json(candidate))
    payload["input"]["project_fingerprint"] = ZERO_HASH
    contradictory = seal_analysis_run(
        AnalysisRun.model_validate_json(json.dumps(payload), strict=True)
    )

    for invalid in (unsealed, contradictory):
        with pytest.raises(ReproducibilityInputError):
            compare_run_objects(
                baseline,
                invalid,
                tolerance_policy=tolerance_policy(),
            )
