"""The optional studies share one immutable analysis-run path."""

import json
from importlib.resources import files

import pytest
from tests.unit._typed_fixture import variant_document

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.io.model_evidence import ModelEvidenceMismatchError
from cryoopt.io.run_integrity import (
    identities_match,
    result_fingerprint,
    run_checksum,
    seal_analysis_run,
)
from cryoopt.io.run_json import RunJsonError, analysis_run_json, load_analysis_run


def _project(reference_bytes: bytes, *, capital: float = 100_000) -> bytes:
    document = json.loads(reference_bytes)
    document["schema_version"] = 2
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    document["model_policy"]["model_versions"].update(
        {"SM-QUB-001": "1.0.0", "SM-CST-001": "1.0.0"}
    )
    scenario = document["scenarios"][0]
    scenario["study"] = {
        "device": {
            "qubit": {
                "stage_id": "stage-4k",
                "frequency": {"value": 5, "unit": "GHz"},
                "temperature": {
                    "kind": "measured",
                    "temperature": {"value": 20, "unit": "mK"},
                    "source_note": "Separate device thermometer",
                },
                "max_excited_population": 0.01,
            }
        },
        "cost": {
            "currency": "USD",
            "price_year": 2026,
            "horizon_years": 5,
            "line_items": [
                {
                    "item_id": "refrigerator",
                    "category": "capital",
                    "amount": capital,
                    "description": "Refrigerator",
                    "source_kind": "engineering_assumption",
                    "source_note": "Example supplier estimate",
                }
            ],
        },
    }
    scenario["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "research-workload",
        "kind": "nominal",
        "required_for_design": True,
        "required_stage_ids": ["stage-4k"],
        "required_study_constraints": ["qubit_population"],
    }
    return json.dumps(document).encode()


def test_study_run_seals_and_reopens_with_study_results(
    reference_bytes: bytes,
) -> None:
    run = analyze_project_bytes(_project(reference_bytes))
    assert isinstance(run, AnalysisRunV2)
    assert run.study_results.device is not None
    assert run.study_results.device.qubit_temperature_k == 0.02
    assert run.study_results.device.qubit_frequency_hz == 5e9
    assert run.study_results.device.max_excited_population == 0.01
    assert run.study_results.device.qubit_budget_met is True
    assert run.study_results.cost is not None
    assert run.study_results.cost.capital_total == 100_000
    assert run.study_results.cost.line_items[0].item_id == "refrigerator"
    assert run.study_results.cost.ownership_total is None
    assert run.study_results.cost.missing_categories == (
        "electricity",
        "maintenance",
        "helium_loss",
    )
    assert run.study_results.operating_case is not None
    assert run.study_results.operating_case.overall_requirements_met is True
    assert identities_match(run)
    reopened = load_analysis_run(analysis_run_json(run))
    assert isinstance(reopened, AnalysisRunV2)
    assert reopened.study_results == run.study_results
    assert identities_match(reopened)


def test_legacy_study_evidence_reopens_without_rewriting_hashes(
    reference_bytes: bytes,
) -> None:
    current = analyze_project_bytes(_project(reference_bytes))
    assert isinstance(current, AnalysisRunV2)
    legacy = seal_analysis_run(_with_legacy_evidence(current))
    encoded = analysis_run_json(legacy)

    reopened = load_analysis_run(encoded)

    assert reopened == legacy
    assert reopened.result_fingerprint == legacy.result_fingerprint
    assert reopened.checksum == legacy.checksum
    assert reopened.evidence_snapshot != current.evidence_snapshot


def test_mixed_study_evidence_is_rejected_even_when_rehashed(
    reference_bytes: bytes,
) -> None:
    current = analyze_project_bytes(_project(reference_bytes))
    assert isinstance(current, AnalysisRunV2)
    legacy = _with_legacy_evidence(current)
    mixed_evidence = tuple(
        old if old.model_id == "SM-CST-001" else new
        for new, old in zip(
            current.evidence_snapshot, legacy.evidence_snapshot, strict=True
        )
    )
    mixed = current.model_copy(update={"evidence_snapshot": mixed_evidence})
    with pytest.raises(ModelEvidenceMismatchError):
        seal_analysis_run(mixed)

    with_result = mixed.model_copy(
        update={"result_fingerprint": result_fingerprint(mixed)}
    )
    rehashed = with_result.model_copy(
        update={"artifact_hash": run_checksum(with_result)}
    )
    encoded = json.dumps(rehashed.model_dump(mode="json", exclude_none=True)).encode()
    with pytest.raises(RunJsonError) as error:
        load_analysis_run(encoded)
    assert error.value.code == "RUN_MODEL_EVIDENCE_MISMATCH"


def _with_legacy_evidence(run: AnalysisRunV2) -> AnalysisRunV2:
    historical = json.loads(
        files("cryoopt").joinpath("resources", "model_evidence.v2.json").read_bytes()
    )
    cards = {item["model_id"]: item for item in historical["models"]}
    snapshots = []
    for item in run.evidence_snapshot:
        card = cards.get(item.model_id)
        if card is None:
            snapshots.append(item)
            continue
        reference = item.model_card.model_copy(
            update={
                "version": card["card_version"],
                "artifact_hash": card["card_hash"],
                "applicability_note": card["applicability_note"],
            }
        )
        snapshots.append(item.model_copy(update={"model_card": reference}))
    return run.model_copy(update={"evidence_snapshot": tuple(snapshots)})


def test_supplied_cost_changes_study_result_identity(reference_bytes: bytes) -> None:
    baseline = analyze_project_bytes(_project(reference_bytes))
    revised = analyze_project_bytes(_project(reference_bytes, capital=110_000))
    assert isinstance(baseline, AnalysisRunV2)
    assert isinstance(revised, AnalysisRunV2)
    assert baseline.input.input_fingerprint != revised.input.input_fingerprint
    assert baseline.result_fingerprint != revised.result_fingerprint


def test_changed_saved_study_value_fails_identity(reference_bytes: bytes) -> None:
    run = analyze_project_bytes(_project(reference_bytes))
    assert isinstance(run, AnalysisRunV2)
    assert run.study_results.cost is not None
    changed_cost = run.study_results.cost.model_copy(update={"capital_total": 1.0})
    changed_studies = run.study_results.model_copy(update={"cost": changed_cost})
    tampered = run.model_copy(update={"study_results": changed_studies})
    assert identities_match(tampered) is False


def test_operating_case_checks_declared_cable_counts(reference_bytes: bytes) -> None:
    source = json.dumps(variant_document(reference_bytes)).encode()
    document = json.loads(_project(source))
    document["scenarios"][0]["operating_case"]["required_channels"] = [
        {
            "channel_kind": "readout",
            "count": 3,
            "cable_assembly_ids": ["cable-1"],
        }
    ]
    run = analyze_project_bytes(json.dumps(document).encode())
    assert isinstance(run, AnalysisRunV2)
    case = run.study_results.operating_case
    assert case is not None
    assert case.available_channels["readout"] == 2
    assert case.channel_requirements_met is False
    assert case.overall_requirements_met is False


def test_fitted_response_is_saved_with_holdout_evidence(reference_bytes: bytes) -> None:
    document = json.loads(_project(reference_bytes))
    scenario = document["scenarios"][0]
    scenario["installation_id"] = "test-installation"
    scenario["operating_configuration_id"] = "config-a"
    scenario["operating_state_id"] = "state-a"
    scenario["study"]["fit"] = {
        "dataset_id": "test-response",
        "candidate_families": ["mxc_affine"],
        "criterion": {
            "intended_use": (
                "Predict this configured stage within the declared load range"
            ),
            "metric": "mae",
            "tolerance": {"value": 0.001, "unit": "K"},
            "declared_before_evaluation": True,
            "source_note": "Synthetic acceptance threshold",
        },
    }
    document["model_policy"]["model_versions"]["SM-FIT-001"] = "1.0.0"
    document["response_datasets"] = [
        {
            "kind": "mxc",
            "dataset_id": "test-response",
            "dataset_version": "1.0.0",
            "installation_id": "test-installation",
            "operating_configuration_id": "config-a",
            "operating_state_id": "state-a",
            "target_stage_id": "stage-4k",
            "load_reference": "applied_incremental",
            "load_zero_reference": "No added test heater power",
            "temperature_unit": "K",
            "power_unit": "W",
            "source_note": "Synthetic measurements",
            "domain": {"power_min": 0, "power_max": 2},
            "points": [
                {
                    "point_id": "p0",
                    "role": "calibration",
                    "applied_power": 0,
                    "temperature": 4,
                },
                {
                    "point_id": "p1",
                    "role": "calibration",
                    "applied_power": 1,
                    "temperature": 5,
                },
                {
                    "point_id": "p2",
                    "role": "holdout",
                    "applied_power": 2,
                    "temperature": 6,
                },
            ],
        }
    ]
    run = analyze_project_bytes(json.dumps(document).encode())
    assert isinstance(run, AnalysisRunV2)
    fit = run.study_results.fit
    assert fit is not None
    assert fit.predeclared_holdout_threshold_status == "met"
    assert fit.candidates[0].holdout_mae_k is not None
    assert fit.candidates[0].holdout_mae_k < 1e-9
    assert fit.declared_domain_si["power_max_w"] == 2
    reopened = load_analysis_run(analysis_run_json(run))
    assert isinstance(reopened, AnalysisRunV2)
    assert reopened.study_results.fit == fit
