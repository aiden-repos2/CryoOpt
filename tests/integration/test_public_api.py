import json
from copy import deepcopy
from pathlib import Path
from typing import Any, cast

from cryoopt import (
    AnalysisRun,
    ScenarioDiff,
    analysis_run_json,
    analyze_project_bytes,
    compare_project_bytes,
    diff_csv_files,
    export_result_file,
    load_analysis_run,
    load_scenario_diff,
    run_csv_files,
    scenario_diff_json,
    validate_project_bytes,
    write_analysis_run,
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


def test_public_diff_persistence_and_tables_share_one_document(
    reference_bytes: bytes,
) -> None:
    document = cast(dict[str, Any], json.loads(reference_bytes))
    scenarios = cast(list[dict[str, Any]], document["scenarios"])
    candidate = deepcopy(scenarios[0])
    candidate["scenario_id"] = "candidate"
    candidate["name"] = "Candidate"
    scenarios.append(candidate)

    outcome = compare_project_bytes(
        json.dumps(document).encode(), baseline_scenario_id="baseline"
    )
    assert isinstance(outcome, ScenarioDiff)

    restored = load_scenario_diff(scenario_diff_json(outcome))
    tables = diff_csv_files(restored)

    assert restored == outcome
    assert {item.name for item in tables} == {
        "comparison_summary.csv",
        "comparison_outcomes.csv",
        "comparison_metrics.csv",
        "comparison_diagnostics.csv",
    }


def test_public_export_service_consumes_a_persisted_run(
    reference_bytes: bytes, tmp_path: Path
) -> None:
    outcome = analyze_project_bytes(reference_bytes)
    assert isinstance(outcome, AnalysisRun)
    source = tmp_path / "run.json"
    destination = tmp_path / "bundle"
    write_analysis_run(source, outcome)

    manifest = export_result_file(source, destination)

    assert manifest.checksum == outcome.checksum
    assert (destination / "manifest.json").is_file()
    assert all((destination / item.filename).is_file() for item in manifest.files)
