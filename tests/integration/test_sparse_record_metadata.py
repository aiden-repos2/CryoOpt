import csv
import io
import json
from pathlib import Path
from typing import Any

import pytest
from tests.integration.test_catalog_record_metadata import _catalog_project

from cryoopt import (
    AnalysisRun,
    analysis_run_json,
    analyze_project_file,
    canonical_catalog_json,
    catalog_content_hash,
    catalog_csv_files,
    load_analysis_run,
    load_catalog_csv,
    load_catalog_file,
)


def _persist_catalog(project_path: Path, payload: dict[str, Any]) -> None:
    payload["manifest"]["content_hash"] = catalog_content_hash(payload)
    (project_path.parent / "catalog.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    project = json.loads(project_path.read_bytes())
    project["catalog_manifests"] = [payload["manifest"]]
    project_path.write_text(json.dumps(project), encoding="utf-8")


@pytest.mark.parametrize("citation_only", [False, True])
@pytest.mark.parametrize("explicit_null", [False, True])
def test_sparse_metadata_preserves_hash_significant_defaults_and_nulls(
    reference_bytes: bytes,
    tmp_path: Path,
    citation_only: bool,
    explicit_null: bool,
) -> None:
    project_path, original = _catalog_project(
        tmp_path / "sparse", reference_bytes, annotated=False
    )
    payload = json.loads(canonical_catalog_json(original))
    record = payload["records"][0]["record"]
    metadata: dict[str, Any] = (
        {"citations": [{"citation": "Synthetic sparse citation."}]}
        if citation_only
        else {"uncertainties": [{"property_name": "unreported uncertainty"}]}
    )
    if explicit_null:
        metadata["note"] = None
    record["provenance"] = metadata
    _persist_catalog(project_path, payload)
    catalog = load_catalog_file((project_path.parent / "catalog.json").read_bytes())
    assert json.loads(canonical_catalog_json(catalog)) == payload

    tables = {item.name: item.data for item in catalog_csv_files(catalog)}
    restored = load_catalog_csv(
        tables["catalog.metadata.json"], tables["catalog.records.csv"]
    )
    assert restored == catalog
    assert json.loads(canonical_catalog_json(restored)) == payload
    rows = csv.DictReader(io.StringIO(tables["catalog.records.csv"].decode()))
    exported = next(row for row in rows if row["record_id"] == record["record_id"])
    assert json.loads(exported["record_json"])["provenance"] == metadata
    outcome = analyze_project_file(project_path)
    assert isinstance(outcome, AnalysisRun)
    assert load_analysis_run(analysis_run_json(outcome)) == outcome


def test_supplied_approved_review_cannot_promote_pending_catalog_evidence(
    reference_bytes: bytes, tmp_path: Path
) -> None:
    project_path, original = _catalog_project(
        tmp_path / "pending", reference_bytes, annotated=True
    )
    payload = json.loads(canonical_catalog_json(original))
    payload["manifest"]["expected_evidence_status"] = "validated"
    for entry in payload["records"]:
        entry["review_decision"] = "pending"
        assert entry["record"]["provenance"]["reviews"][0]["decision"] == "approved"
    _persist_catalog(project_path, payload)

    outcome = analyze_project_file(project_path)
    assert isinstance(outcome, AnalysisRun)
    run = load_analysis_run(analysis_run_json(outcome))
    assert all(
        item.evidence_status.value == "unreviewed" for item in run.catalog_snapshot
    )
    assert all(
        item.evidence_status.value in {"unreviewed", "not_assessed"}
        for item in run.contributions
        if item.data_references
    )
