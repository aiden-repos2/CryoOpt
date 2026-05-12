import json
from copy import deepcopy
from pathlib import Path
from typing import Any, cast

import pytest

from cryoopt.application.catalog_resources import load_project_catalogs
from cryoopt.catalogs.errors import CatalogResolutionError
from cryoopt.contracts.project import SystemProject
from cryoopt.io.catalog_json import catalog_content_hash

ROOT = Path(__file__).parents[2]
SOURCE_PROJECT = ROOT / "examples/golden/gld_009/project.json"
SOURCE_CATALOG = ROOT / "examples/golden/gld_009/catalog.json"


def _documents() -> tuple[dict[str, Any], dict[str, Any]]:
    project = cast(dict[str, Any], json.loads(SOURCE_PROJECT.read_bytes()))
    catalog = cast(dict[str, Any], json.loads(SOURCE_CATALOG.read_bytes()))
    return project, catalog


def _write_case(
    directory: Path,
    project: dict[str, Any],
    catalog: dict[str, Any],
) -> tuple[Path, SystemProject]:
    directory.mkdir()
    catalog_path = directory / "catalog.json"
    catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
    project_path = directory / "project.json"
    project_path.write_text(json.dumps(project), encoding="utf-8")
    parsed = SystemProject.model_validate_json(project_path.read_bytes(), strict=True)
    return project_path, parsed


def test_project_catalog_resource_loads_to_an_exact_registry(tmp_path: Path) -> None:
    project_document, catalog_document = _documents()
    project_path, project = _write_case(
        tmp_path / "project", project_document, catalog_document
    )

    registry = load_project_catalogs(project_path, project)

    snapshot = registry.verify_manifest(project.catalog_manifests[0])
    assert tuple(entry.record.record_id for entry in snapshot.records) == (
        "gld-009-approved-capacity",
        "gld-009-quarantined-capacity",
    )


def test_resource_manifest_must_match_the_project_pin(tmp_path: Path) -> None:
    project_document, catalog_document = _documents()
    manifests = cast(list[dict[str, Any]], project_document["catalog_manifests"])
    manifests[0]["expected_licensing_status"] = "metadata_only"
    project_path, project = _write_case(
        tmp_path / "project", project_document, catalog_document
    )

    with pytest.raises(CatalogResolutionError) as raised:
        load_project_catalogs(project_path, project)

    assert raised.value.code == "CAT_MANIFEST_MISMATCH"
    assert raised.value.context["mismatched_fields"] == (
        "expected_licensing_status",
    )


def test_changed_catalog_payload_fails_hash_verification(tmp_path: Path) -> None:
    project_document, catalog_document = _documents()
    changed = deepcopy(catalog_document)
    records = cast(list[dict[str, Any]], changed["records"])
    records[0]["review_decision"] = "pending"
    project_path, project = _write_case(
        tmp_path / "project", project_document, changed
    )

    with pytest.raises(CatalogResolutionError) as raised:
        load_project_catalogs(project_path, project)

    assert raised.value.code == "CATALOG_HASH_MISMATCH"
    assert raised.value.context["path"] == "/catalog_manifests/0"


def test_record_type_mismatch_is_a_typed_schema_failure(tmp_path: Path) -> None:
    project_document, catalog_document = _documents()
    changed = deepcopy(catalog_document)
    records = cast(list[dict[str, Any]], changed["records"])
    records[0]["record_type"] = "material"
    manifest = cast(dict[str, Any], changed["manifest"])
    manifest["content_hash"] = catalog_content_hash(changed)
    project_manifests = cast(
        list[dict[str, Any]], project_document["catalog_manifests"]
    )
    project_manifests[0]["content_hash"] = manifest["content_hash"]
    project_path, project = _write_case(
        tmp_path / "project", project_document, changed
    )

    with pytest.raises(CatalogResolutionError) as raised:
        load_project_catalogs(project_path, project)

    assert raised.value.code == "CATALOG_SCHEMA_INVALID"
    assert raised.value.context["path"] == "/catalog_manifests/0"


def test_symlinked_resource_cannot_escape_project_directory(tmp_path: Path) -> None:
    project_document, catalog_document = _documents()
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps(catalog_document), encoding="utf-8")
    project_directory = tmp_path / "project"
    project_directory.mkdir()
    link = project_directory / "catalog.json"
    link.symlink_to(outside)
    project_path = project_directory / "project.json"
    project_path.write_text(json.dumps(project_document), encoding="utf-8")
    project = SystemProject.model_validate_json(project_path.read_bytes(), strict=True)

    with pytest.raises(CatalogResolutionError) as raised:
        load_project_catalogs(project_path, project)

    assert raised.value.code == "CAT_RESOURCE_OUTSIDE_PROJECT"


def test_bundled_catalog_requires_an_explicit_registry(tmp_path: Path) -> None:
    project_document, catalog_document = _documents()
    catalog_manifest = cast(dict[str, Any], catalog_document["manifest"])
    project_manifests = cast(
        list[dict[str, Any]], project_document["catalog_manifests"]
    )
    for manifest in (catalog_manifest, project_manifests[0]):
        manifest["source_kind"] = "bundled"
        manifest.pop("resource_path")
    catalog_manifest["content_hash"] = catalog_content_hash(catalog_document)
    project_manifests[0]["content_hash"] = catalog_manifest["content_hash"]
    project_path, project = _write_case(
        tmp_path / "project", project_document, catalog_document
    )

    with pytest.raises(CatalogResolutionError) as raised:
        load_project_catalogs(project_path, project)

    assert raised.value.code == "CAT_BUNDLED_REGISTRY_REQUIRED"


def test_catalog_symlink_loop_is_a_typed_resource_error(tmp_path: Path) -> None:
    project_document, catalog_document = _documents()
    project_path, project = _write_case(
        tmp_path / "project", project_document, catalog_document
    )
    catalog_path = project_path.parent / "catalog.json"
    catalog_path.unlink()
    catalog_path.symlink_to("catalog.json")

    with pytest.raises(CatalogResolutionError) as raised:
        load_project_catalogs(project_path, project)

    assert raised.value.code == "CAT_RESOURCE_UNAVAILABLE"
