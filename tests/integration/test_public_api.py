from cryoopt import (
    AnalysisRun,
    analysis_run_json,
    analyze_project_bytes,
    load_analysis_run,
    run_csv_files,
    validate_project_bytes,
)
from cryoopt.contracts.validation import ValidationStatus


def test_public_validation_and_analysis_share_the_same_project_identity(
    reference_bytes: bytes,
) -> None:
    report = validate_project_bytes(reference_bytes)
    outcome = analyze_project_bytes(reference_bytes)

    assert report.status is ValidationStatus.VALID
    assert isinstance(outcome, AnalysisRun)
    assert report.input_fingerprint == outcome.input.project_fingerprint


def test_public_run_persistence_and_tables_consume_one_frozen_run(
    reference_bytes: bytes,
) -> None:
    outcome = analyze_project_bytes(reference_bytes)
    assert isinstance(outcome, AnalysisRun)

    restored = load_analysis_run(analysis_run_json(outcome))
    tables = run_csv_files(restored)

    assert restored == outcome
    assert {item.name for item in tables} >= {
        "run_summary.csv",
        "stages.csv",
        "contributions.csv",
    }
