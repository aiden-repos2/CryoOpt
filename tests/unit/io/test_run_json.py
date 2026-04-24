import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from cryoopt.application.analyze_project import (
    analyze_project_bytes,
    analyze_project_file,
)
from cryoopt.application.run_context import RunContext
from cryoopt.contracts.project import Scenario, SystemProject
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.run import AnalysisRun, RunEnvironment
from cryoopt.io.model_evidence import ModelEvidenceMismatchError
from cryoopt.io.run_fingerprints import scientific_payload_fingerprint
from cryoopt.io.run_integrity import (
    result_fingerprint,
    run_checksum,
    seal_analysis_run,
)
from cryoopt.io.run_json import (
    RunJsonError,
    analysis_run_json,
    load_analysis_run,
    read_run_bytes,
    write_analysis_run,
)
from cryoopt.normalization.project import (
    canonical_json_value,
    normalize_scenario_snapshot,
)

ROOT = Path(__file__).parents[3]
GLD009 = ROOT / "examples/golden/gld_009/project.json"


def _context() -> RunContext:
    return RunContext(
        run_id="run-persistence",
        created_at_utc=datetime(2026, 8, 4, 12, 0, tzinfo=UTC),
        environment=RunEnvironment(
            python_version="3.12.0",
            platform="test",
            dependencies=("pint==0.24", "pydantic==2.10", "scipy==1.15"),
        ),
    )


def _run(reference_bytes: bytes) -> AnalysisRun:
    result = analyze_project_bytes(reference_bytes, context=_context())
    assert isinstance(result, AnalysisRun)
    return result


def _payload(run: AnalysisRun) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(analysis_run_json(run)))


def test_pretty_and_compact_run_json_round_trip(reference_bytes: bytes) -> None:
    run = _run(reference_bytes)

    pretty = analysis_run_json(run)
    compact = analysis_run_json(run, indent=None)

    assert load_analysis_run(pretty) == run
    assert load_analysis_run(compact) == run
    assert len(compact) < len(pretty)
    assert compact.endswith(b"\n")


def test_atomic_run_writer_round_trips(reference_bytes: bytes, tmp_path: Path) -> None:
    run = _run(reference_bytes)
    destination = tmp_path / "nested" / "run.json"

    write_analysis_run(destination, run)

    assert load_analysis_run(read_run_bytes(destination)) == run


@pytest.mark.parametrize(
    ("mutate", "code"),
    (
        (
            lambda payload: payload.update(run_id="run-tampered"),
            "RUN_ARTIFACT_HASH_MISMATCH",
        ),
        (
            lambda payload: payload["engine"].update(package_version="9.9.9"),
            "RUN_RESULT_FINGERPRINT_MISMATCH",
        ),
        (
            lambda payload: payload["input"]["normalized_project_snapshot"].update(
                tampered=True
            ),
            "RUN_PROJECT_FINGERPRINT_MISMATCH",
        ),
        (
            lambda payload: payload["input"]["normalized_snapshot"].update(
                tampered=True
            ),
            "RUN_INPUT_FINGERPRINT_MISMATCH",
        ),
    ),
)
def test_integrity_corruption_is_identified_precisely(
    reference_bytes: bytes,
    mutate: Any,
    code: str,
) -> None:
    payload = _payload(_run(reference_bytes))
    mutate(payload)

    with pytest.raises(RunJsonError) as raised:
        load_analysis_run(json.dumps(payload).encode())

    assert raised.value.code == code


def test_cross_field_contradiction_fails_schema_admissibility(
    reference_bytes: bytes,
) -> None:
    payload = _payload(_run(reference_bytes))
    payload["status"]["calculation_status"] = "incomplete"

    with pytest.raises(RunJsonError) as raised:
        load_analysis_run(json.dumps(payload).encode())

    assert raised.value.code == "RUN_SCHEMA_INVALID"


def test_embedded_source_must_reproduce_the_authored_project_snapshot(
    reference_bytes: bytes,
) -> None:
    payload = _payload(_run(reference_bytes))
    scenario = payload["input"]["source_project_snapshot"]["scenarios"][0]
    scenario["system"]["heat_sources"][0]["power"]["value"] = 0.009

    with pytest.raises(RunJsonError) as raised:
        load_analysis_run(json.dumps(payload).encode())

    assert raised.value.code == "RUN_PROJECT_SNAPSHOT_MISMATCH"


def test_calculation_snapshot_must_match_selected_source_intent(
    reference_bytes: bytes,
) -> None:
    payload = _payload(_run(reference_bytes))
    scenario = payload["input"]["calculation_scenario_snapshot"]
    scenario["system"]["heat_sources"][0]["power"]["value"] = 0.009

    with pytest.raises(RunJsonError) as raised:
        load_analysis_run(json.dumps(payload).encode())

    assert raised.value.code == "RUN_SCENARIO_SOURCE_MISMATCH"


def test_resealed_catalog_record_mutation_fails_exact_record_hash() -> None:
    source = analyze_project_file(GLD009, scenario_id="applicable-control")
    assert isinstance(source, AnalysisRun)
    payload = _payload(source)
    scenario_payload = payload["input"]["calculation_scenario_snapshot"]
    record = scenario_payload["system"]["nodes"][1]["capacity"]["record"]
    record["capacity_model"]["capacity"]["value"] = 0.006
    scenario = Scenario.model_validate_json(
        json.dumps(scenario_payload),
        strict=True,
    )
    source_project = source.input.source_project_snapshot
    project = SystemProject.model_construct(
        **{
            field: getattr(source_project, field)
            for field in type(source_project).model_fields
            if field != "scenarios"
        },
        scenarios=(scenario,),
    )
    normalized = normalize_scenario_snapshot(
        source.input.source_project_snapshot,
        project,
        source.input.scenario_id,
    )
    snapshot = canonical_json_value(normalized.scientific_content)
    assert isinstance(snapshot, dict)
    payload["input"]["normalized_snapshot"] = snapshot
    payload["input"]["input_fingerprint"] = scientific_payload_fingerprint(snapshot)
    draft = AnalysisRun.model_validate_json(json.dumps(payload), strict=True)
    resealed = seal_analysis_run(draft)
    encoded = json.dumps(resealed.model_dump(mode="json", exclude_none=True)).encode()

    with pytest.raises(RunJsonError) as raised:
        load_analysis_run(encoded)

    assert raised.value.code == "RUN_SCENARIO_SOURCE_MISMATCH"


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("artifact_hash", "sha256:" + "f" * 64),
        ("status", EvidenceStatus.VALIDATED),
    ),
)
def test_sealer_rejects_fabricated_model_evidence(
    reference_bytes: bytes,
    field: str,
    value: object,
) -> None:
    forged = _forged_model_evidence(_run(reference_bytes), field, value)

    with pytest.raises(ModelEvidenceMismatchError, match="authoritative manifest"):
        seal_analysis_run(forged)


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("artifact_hash", "sha256:" + "f" * 64),
        ("status", EvidenceStatus.VALIDATED),
    ),
)
def test_loader_rejects_fabricated_model_evidence_after_resealing(
    reference_bytes: bytes,
    field: str,
    value: object,
) -> None:
    forged = _forged_model_evidence(_run(reference_bytes), field, value)
    with_result = forged.model_copy(
        update={"result_fingerprint": result_fingerprint(forged)}
    )
    resealed = with_result.model_copy(
        update={"artifact_hash": run_checksum(with_result)}
    )
    encoded = json.dumps(resealed.model_dump(mode="json", exclude_none=True)).encode()

    with pytest.raises(RunJsonError) as raised:
        load_analysis_run(encoded)

    assert raised.value.code == "RUN_MODEL_EVIDENCE_MISMATCH"


def test_strict_reader_rejects_duplicate_keys_and_nonfinite_numbers(
    reference_bytes: bytes,
) -> None:
    data = analysis_run_json(_run(reference_bytes), indent=None)
    duplicate = data.replace(b"{", b'{"run_schema_version":1,', 1)
    nonfinite = data.replace(b"{", b'{"unexpected":NaN,', 1)

    for invalid in (duplicate, nonfinite):
        with pytest.raises(RunJsonError) as raised:
            load_analysis_run(invalid)
        assert raised.value.code == "RUN_JSON_INVALID"


def test_writer_refuses_an_unsealed_run(reference_bytes: bytes) -> None:
    run = _run(reference_bytes).model_copy(
        update={"artifact_hash": "sha256:" + "0" * 64}
    )

    with pytest.raises(RunJsonError) as raised:
        analysis_run_json(run)

    assert raised.value.code == "RUN_ARTIFACT_HASH_MISMATCH"


def _forged_model_evidence(run: AnalysisRun, field: str, value: object) -> AnalysisRun:
    original = run.evidence_snapshot[0]
    model_card = original.model_card.model_copy(update={field: value})
    replacement = original.model_copy(update={"model_card": model_card})
    return run.model_copy(
        update={"evidence_snapshot": (replacement, *run.evidence_snapshot[1:])}
    )
