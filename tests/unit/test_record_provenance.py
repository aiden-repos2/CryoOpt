import json
from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError
from tests.unit._typed_fixture import variant_document

from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.record_provenance import (
    RecordProvenance,
    SourceCitation,
    SourceLicense,
)
from cryoopt.normalization.project import normalize_project, normalize_scenario_snapshot


def test_source_citation_preserves_source_pointers_without_fetching() -> None:
    citation = SourceCitation.model_validate_json(json.dumps({
        "citation": "Example Lab. Calibration record, revision 3.",
        "source_type": "laboratory", "authors": ["A. Researcher"],
        "title": "Calibration record", "organization": "Example Lab",
        "publisher": "Example repository", "persistent_id": "lab:record-3",
        "url": "https://example.invalid/not-fetched", "retrieved_date": "2026-09-06",
        "locator": "Revision 3, table 2, page 4",
    }), strict=True)

    assert citation.retrieved_date == date(2026, 9, 6)
    assert citation.authors == ("A. Researcher",)
    assert citation.source_type == "laboratory"


def test_rights_are_supplied_statements_not_automatic_approval() -> None:
    license = SourceLicense(identifier="Custom-permission-not-registry-checked")

    assert license.redistribution == "unknown"
    assert RecordProvenance().license is None
    assert RecordProvenance().uncertainties == ()


@pytest.mark.parametrize(
    ("contract", "payload"),
    [
        (SourceCitation, {"citation": ""}),
        (SourceCitation, {"citation": "x" * 10_001}),
        (SourceCitation, {"citation": "Test", "authors": [""]}),
        (SourceCitation, {"citation": "Test", "url": ""}),
        (SourceCitation, {"citation": "Test", "retrieved_date": "not-a-date"}),
        (SourceCitation, {"citation": "Test", "source_type": "unrecognized"}),
        (SourceLicense, {"redistribution": "approved"}),
        (SourceLicense, {"identifier": ""}),
        (SourceLicense, {"conditions": "x" * 10_001}),
        (RecordProvenance, {"unexpected": "retained?"}),
    ],
)
def test_metadata_contracts_reject_invalid_and_unknown_fields(
    contract: type[SourceCitation | SourceLicense | RecordProvenance],
    payload: dict[str, Any],
) -> None:
    with pytest.raises(ValidationError):
        contract.model_validate_json(json.dumps(payload), strict=True)


def test_metadata_is_deeply_immutable_and_copy_updates_are_validated() -> None:
    authored = {"citations": [{"citation": "Original source", "authors": ["Author"]}]}
    original = RecordProvenance.model_validate_json(json.dumps(authored))
    updated = original.model_copy(update={"note": "Added context"})
    authored["citations"][0]["authors"] = ["Changed outside"]

    assert updated.citations[0].authors == ("Author",)
    assert original.note is None
    with pytest.raises(ValidationError):
        updated.citations[0].citation = "Changed inside"
    with pytest.raises(ValidationError):
        updated.model_copy(update={"note": ""})


@pytest.mark.parametrize("family", ["material", "capacity", "radiation", "cable"])
def test_record_metadata_does_not_change_physical_normalization(
    reference_bytes: bytes, family: str,
) -> None:
    document = variant_document(reference_bytes)
    before = SystemProject.model_validate_json(json.dumps(document))
    system = document["scenarios"][0]["system"]
    records = {
        "material": system["thermal_paths"][0]["material"],
        "capacity": system["nodes"][1]["capacity"]["record"],
        "radiation": system["thermal_paths"][1]["evidence"],
        "cable": system["cable_assemblies"][0]["construction"],
    }
    records[family]["provenance"] = {
        "citations": [{"citation": "Researcher's supplied source"}],
        "license": {"redistribution": "user_supplied", "identifier": "CC0-1.0"},
        "uncertainties": [{"property_name": "Descriptive label only"}],
    }
    after = SystemProject.model_validate_json(json.dumps(document))

    assert normalize_project(before) == normalize_project(after)
    assert normalize_scenario_snapshot(before, before, "baseline") == (
        normalize_scenario_snapshot(after, after, "baseline")
    )
    assert before.model_dump_json() != after.model_dump_json()
    assert '"provenance"' not in before.model_dump_json(exclude_none=True)
