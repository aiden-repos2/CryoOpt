import json
from pathlib import Path
from typing import Any, cast

from cryoopt.application.analyze_project import analyze_project_file
from cryoopt.application.validate_project import validate_project_file
from cryoopt.catalogs.registry import CatalogRegistry
from cryoopt.catalogs.snapshots import CatalogRecordEntry, CatalogSnapshot
from cryoopt.contracts.catalog import (
    CatalogManifestReference,
    LicensingStatus,
    SourceKind,
)
from cryoopt.contracts.catalog_file import CatalogFile
from cryoopt.contracts.provenance import EvidenceStatus, ReviewDecision
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationStatus

ROOT = Path(__file__).parents[2]
SOURCE_PROJECT = ROOT / "examples/golden/gld_009/project.json"
SOURCE_CATALOG = ROOT / "examples/golden/gld_009/catalog.json"


def test_file_validation_merges_local_and_bundled_catalogs(
    tmp_path: Path,
) -> None:
    project_path, bundled_registry = _mixed_catalog_case(tmp_path)

    report = validate_project_file(
        project_path,
        catalog_registry=bundled_registry,
    )

    assert report.status is ValidationStatus.VALID


def test_selected_file_scenario_loads_local_catalog_beside_bundled_seed(
    tmp_path: Path,
) -> None:
    project_path, bundled_registry = _mixed_catalog_case(tmp_path)

    outcome = analyze_project_file(
        project_path,
        scenario_id="applicable-control",
        catalog_registry=bundled_registry,
    )

    assert isinstance(outcome, AnalysisRun)
    assert tuple(item.catalog_id for item in outcome.catalog_snapshot) == (
        "gld-009-capacity-catalog",
    )


def _mixed_catalog_case(tmp_path: Path) -> tuple[Path, CatalogRegistry]:
    document = cast(dict[str, Any], json.loads(SOURCE_PROJECT.read_bytes()))
    catalog = CatalogFile.model_validate_json(
        SOURCE_CATALOG.read_bytes(),
        strict=True,
    )
    bundled_manifest = CatalogManifestReference(
        catalog_id="mixed-bundled-capacity",
        catalog_version="1.0.0",
        content_hash="sha256:" + "b" * 64,
        source_kind=SourceKind.BUNDLED,
        expected_evidence_status=EvidenceStatus.UNREVIEWED,
        expected_licensing_status=LicensingStatus.APPROVED,
    )
    manifests = cast(list[dict[str, Any]], document["catalog_manifests"])
    manifests.append(bundled_manifest.model_dump(mode="json"))
    scenarios = cast(list[dict[str, Any]], document["scenarios"])
    system = cast(dict[str, Any], scenarios[1]["system"])
    nodes = cast(list[dict[str, Any]], system["nodes"])
    capacity = cast(dict[str, Any], nodes[1]["capacity"])
    record = catalog.records[0].record
    capacity["record"] = {
        "source_kind": "catalog",
        "catalog_id": bundled_manifest.catalog_id,
        "record_id": record.record_id,
        "record_version": record.record_version,
    }

    project_path = tmp_path / "project.json"
    project_path.write_text(json.dumps(document), encoding="utf-8")
    (tmp_path / "catalog.json").write_bytes(SOURCE_CATALOG.read_bytes())
    registry = CatalogRegistry(
        (
            CatalogSnapshot(
                bundled_manifest,
                (CatalogRecordEntry(record, ReviewDecision.APPROVED),),
            ),
        )
    )
    return project_path, registry
