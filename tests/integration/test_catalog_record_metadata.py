import csv
import io
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from tests.integration._record_metadata_support import (
    metadata_document,
    nominal_values,
    record_documents,
)

from cryoopt import (
    AnalysisRun,
    CatalogFile,
    analysis_run_json,
    analyze_project_file,
    canonical_catalog_json,
    catalog_content_hash,
    catalog_csv_files,
    load_analysis_run,
    load_catalog_csv,
    load_catalog_file,
    load_system_project,
)


def _reference(record: dict[str, Any]) -> dict[str, str]:
    return {
        "source_kind": "catalog",
        "catalog_id": "custom-data",
        "record_id": record["record_id"],
        "record_version": record["record_version"],
    }


def _catalog_project(
    directory: Path, reference_bytes: bytes, *, annotated: bool
) -> tuple[Path, CatalogFile]:
    document = metadata_document(reference_bytes, annotated=annotated)
    system = document["scenarios"][0]["system"]
    entries: list[dict[str, Any]] = [
        {"record_type": kind, "review_decision": "approved", "record": deepcopy(record)}
        for kind, record in record_documents(system)
    ]
    capacity, material, radiation, cable, nested_material = entries
    cable["record"]["constituents"][0]["material"] = _reference(
        nested_material["record"]
    )
    system["nodes"][1]["capacity"]["record"] = _reference(capacity["record"])
    system["thermal_paths"][0]["material"] = _reference(material["record"])
    system["thermal_paths"][1]["evidence"] = _reference(radiation["record"])
    system["cable_assemblies"][0]["construction"] = _reference(cable["record"])
    catalog = CatalogFile.model_validate_json(
        json.dumps(
            {
                "manifest": {
                    "catalog_id": "custom-data",
                    "catalog_version": "1.0.0",
                    "content_hash": "sha256:" + "0" * 64,
                    "source_kind": "project_relative",
                    "resource_path": "catalog.json",
                    "expected_evidence_status": "unreviewed",
                    "expected_licensing_status": "approved",
                },
                "records": entries,
            }
        )
    )
    payload = catalog.model_dump(mode="json", exclude_none=True)
    manifest = catalog.manifest.model_copy(
        update={"content_hash": catalog_content_hash(payload)}
    )
    catalog = catalog.model_copy(update={"manifest": manifest})
    document["catalog_manifests"] = [manifest.model_dump(mode="json")]
    directory.mkdir()
    (directory / "catalog.json").write_bytes(canonical_catalog_json(catalog))
    project_path = directory / "project.json"
    project_path.write_text(json.dumps(document), encoding="utf-8")
    return project_path, catalog


def test_all_catalog_record_metadata_survives_json_csv_and_nested_run(
    reference_bytes: bytes, tmp_path: Path
) -> None:
    project_path, catalog = _catalog_project(
        tmp_path / "annotated", reference_bytes, annotated=True
    )
    assert load_catalog_file(canonical_catalog_json(catalog)) == catalog
    tables = {item.name: item.data for item in catalog_csv_files(catalog)}
    csv_catalog = load_catalog_csv(
        tables["catalog.metadata.json"], tables["catalog.records.csv"]
    )
    assert csv_catalog == catalog
    rows = csv.DictReader(io.StringIO(tables["catalog.records.csv"].decode()))
    records = {
        item.record.record_id: item.record.model_dump(mode="json", exclude_none=True)
        for item in catalog.records
    }
    for row in rows:
        assert json.loads(row["record_json"]) == records[row["record_id"]]

    (project_path.parent / "catalog.json").write_bytes(
        canonical_catalog_json(csv_catalog)
    )
    outcome = analyze_project_file(project_path)
    assert isinstance(outcome, AnalysisRun)
    run = load_analysis_run(analysis_run_json(outcome))
    assert run == outcome
    assert run.input.source_project_snapshot == load_system_project(
        project_path.read_bytes()
    )
    pins = {item.record_id: item for item in run.catalog_snapshot}
    assert set(pins) == set(records)
    for record_id, record in records.items():
        snapshot = pins[record_id].model_dump(mode="json")["record_snapshot"]
        assert snapshot == record
        assert pins[record_id].evidence_status.value == "unreviewed"
    calculated = record_documents(
        run.input.calculation_scenario_snapshot.system.model_dump(
            mode="json", exclude_none=True
        )
    )
    for _, record in calculated:
        assert record["provenance"] == records[record["record_id"]]["provenance"]

    baseline_path, baseline_catalog = _catalog_project(
        tmp_path / "baseline", reference_bytes, annotated=False
    )
    baseline = analyze_project_file(baseline_path)
    assert isinstance(baseline, AnalysisRun)
    assert nominal_values(run) == nominal_values(baseline)
    assert catalog.manifest.content_hash != baseline_catalog.manifest.content_hash
