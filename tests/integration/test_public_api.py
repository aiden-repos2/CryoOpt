import json
from copy import deepcopy
from pathlib import Path
from typing import Any, cast

import cryoopt
from cryoopt import (
    AnalysisRun,
    CatalogFile,
    ReproducibilityContext,
    ReproducibilityStatus,
    ReproducibilityTolerancePolicy,
    ScenarioDiff,
    ToleranceRule,
    analysis_run_json,
    analyze_project_bytes,
    canonical_project_json,
    catalog_csv_files,
    compare_project_bytes,
    compare_run_objects,
    diff_csv_files,
    export_result_file,
    load_analysis_run,
    load_catalog_csv,
    load_catalog_file,
    load_reference_project,
    load_scenario_diff,
    load_system_project,
    load_validation_report,
    reference_project_bytes,
    run_csv_files,
    scenario_diff_json,
    validate_project_bytes,
    validation_report_json,
    verify_export_bundle,
    write_analysis_run,
    write_system_project,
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
        "comparison_bases.csv",
        "comparison_summary.csv",
        "comparison_outcomes.csv",
        "comparison_metrics.csv",
        "comparison_diagnostics.csv",
    }


def test_alpha_scripts_can_read_and_export_the_same_scenario_diff(
    tmp_path: Path,
) -> None:
    execution = cryoopt.compare_project_execution_bytes(
        reference_project_bytes("wiring"), baseline_scenario_id="baseline"
    )
    assert isinstance(execution, cryoopt.ComparisonExecution)
    diff = execution.diff
    assert diff is execution.comparison
    assert isinstance(diff, cryoopt.ScenarioComparisonArtifactV2)
    assert diff.validate_diff() is diff
    assert diff.validate_study_rows() is diff

    path = tmp_path / "scenarios.json"
    cryoopt.write_scenario_comparison(path, comparison=diff)
    data = cryoopt.read_comparison_bytes(path)
    assert data == scenario_diff_json(diff)
    assert data == cryoopt.scenario_comparison_json(comparison=diff)
    assert cryoopt.load_scenario_comparison(data) == load_scenario_diff(data) == diff
    assert cryoopt.comparison_csv_files(comparison=diff) == diff_csv_files(diff)

    destination = tmp_path / "tables"
    manifest = cryoopt.export_artifact_file(
        artifact_path=path, output_directory=destination
    )
    assert verify_export_bundle(destination) == manifest
    assert manifest.checksum == diff.checksum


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
    assert verify_export_bundle(destination) == manifest


def test_public_project_validation_and_reference_persistence(
    reference_bytes: bytes, tmp_path: Path
) -> None:
    project = load_system_project(reference_bytes)
    destination = tmp_path / "project.json"

    write_system_project(destination, project)
    report = validate_project_bytes(canonical_project_json(project))

    assert load_system_project(destination.read_bytes()) == project
    assert load_validation_report(validation_report_json(report)) == report
    assert reference_project_bytes() == reference_bytes
    assert load_reference_project() == project


def test_public_catalog_csv_exchange_round_trips() -> None:
    root = Path(__file__).parents[2]

    catalog = load_catalog_file(
        (root / "examples/golden/gld_009/catalog.json").read_bytes()
    )
    assert isinstance(catalog, CatalogFile)
    files = {item.name: item.data for item in catalog_csv_files(catalog)}

    restored = load_catalog_csv(
        files["catalog.metadata.json"], files["catalog.records.csv"]
    )

    assert restored == catalog


def test_public_reproducibility_api_compares_sealed_runs(
    reference_bytes: bytes,
) -> None:
    baseline = analyze_project_bytes(reference_bytes)
    candidate = analyze_project_bytes(reference_bytes)
    assert isinstance(baseline, AnalysisRun)
    assert isinstance(candidate, AnalysisRun)
    zero = ToleranceRule(absolute_tolerance=0.0, relative_tolerance=0.0)
    policy = ReproducibilityTolerancePolicy(
        policy_id="public-api-exact",
        policy_version=1,
        power=zero,
        mass=zero,
        duration=zero,
        attenuation=zero,
        dimensionless=zero,
    )

    report = compare_run_objects(
        baseline,
        candidate,
        tolerance_policy=policy,
        context=ReproducibilityContext(
            report_id="public-api-reproducibility",
            created_at_utc=baseline.created_at_utc,
        ),
    )

    assert report.status is ReproducibilityStatus.EXACT
