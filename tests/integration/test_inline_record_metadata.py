import json
import re
from pathlib import Path

from tests.integration._record_metadata_support import (
    metadata_document,
    nominal_values,
    record_documents,
)

from cryoopt import (
    AnalysisRun,
    analysis_run_json,
    analyze_project_bytes,
    canonical_project_json,
    load_analysis_run,
    load_system_project,
    validate_project_bytes,
    write_system_project,
)
from cryoopt.contracts.cables import InlineCableRecord
from cryoopt.contracts.validation import ValidationStatus


def test_inline_metadata_survives_project_and_run_snapshots(
    reference_bytes: bytes, tmp_path: Path
) -> None:
    document = metadata_document(reference_bytes, annotated=True)
    project = load_system_project(json.dumps(document).encode())
    project_path = tmp_path / "custom-cable-project.json"
    write_system_project(project_path, project)
    restored = load_system_project(project_path.read_bytes())
    assert restored == project
    report = validate_project_bytes(canonical_project_json(restored))
    assert report.status is ValidationStatus.VALID
    assert report.source_project_snapshot == project

    outcome = analyze_project_bytes(canonical_project_json(restored))
    assert isinstance(outcome, AnalysisRun)
    run = load_analysis_run(analysis_run_json(outcome))
    assert run == outcome
    assert run.input.source_project_snapshot == project
    expected = record_documents(project.scenarios[0].system.model_dump(mode="json"))
    actual = record_documents(
        run.input.calculation_scenario_snapshot.system.model_dump(mode="json")
    )
    assert len(actual) == 5
    assert {kind for kind, _ in actual} == {
        "capacity",
        "material",
        "radiation",
        "cable",
    }
    for (_, before), (_, after) in zip(expected, actual, strict=True):
        assert after["provenance"] == before["provenance"]
        assert after["provenance"]["uncertainties"][0]["value"]["unit"] == "percent"
        assert after["provenance"]["reviews"][0]["decision"] == "approved"


def test_descriptive_metadata_does_not_change_nominal_physics_or_evidence(
    reference_bytes: bytes,
) -> None:
    baseline = analyze_project_bytes(
        json.dumps(metadata_document(reference_bytes, annotated=False)).encode()
    )
    annotated = analyze_project_bytes(
        json.dumps(metadata_document(reference_bytes, annotated=True)).encode()
    )
    assert isinstance(baseline, AnalysisRun)
    assert isinstance(annotated, AnalysisRun)

    assert nominal_values(annotated) == nominal_values(baseline)
    assert annotated.input.normalized_snapshot == baseline.input.normalized_snapshot
    assert annotated.input.input_fingerprint == baseline.input.input_fingerprint
    assert annotated.input.source_checksum != baseline.input.source_checksum
    assert annotated.status.evidence_status.value in {"unreviewed", "not_assessed"}


def test_documented_metadata_example_fits_the_custom_cable_example() -> None:
    guide_directory = Path(__file__).resolve().parents[2] / "docs/user"
    examples = []
    for filename in ("CUSTOM_CABLES.md", "RECORD_METADATA.md"):
        text = (guide_directory / filename).read_text(encoding="utf-8")
        match = re.search(r"```json\n(.*?)\n```", text, re.DOTALL)
        assert match is not None
        examples.append(json.loads(match.group(1)))
    cable, metadata = examples
    cable["provenance"] = metadata
    cable["constituents"][0]["material"]["provenance"] = metadata

    parsed = InlineCableRecord.model_validate_json(json.dumps(cable))
    assert parsed.provenance is not None
    assert parsed.provenance.uncertainties[0].relative
