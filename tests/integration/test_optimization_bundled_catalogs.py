"""Explicit bundled catalog files must match every optimization source pin."""

import json
from pathlib import Path
from typing import Any

import pytest
from tests.integration._optimization_support import (
    cable_document,
    generated_problem,
    project,
    ref,
)

from cryoopt.application.optimization_bundle import (
    OptimizationBundleError,
    load_optimization_study,
    save_optimization_study,
)
from cryoopt.application.optimization_candidates import OptimizationInputError
from cryoopt.application.optimization_catalogs import (
    OptimizationCatalogError,
    load_optimization_catalogs,
    load_pinned_bundled_catalogs,
)
from cryoopt.application.optimization_evaluation import evaluate_optimization
from cryoopt.application.optimization_workflow import (
    OptimizationStudy,
    run_optimization,
)
from cryoopt.contracts.catalog import CatalogManifestReference, RecordReference
from cryoopt.contracts.optimization_problem import (
    ConstructionOption,
    OptimizationProblem,
)
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.io.catalog_json import catalog_content_hash
from cryoopt.io.project_json import canonical_project_json


def _bundled_case(
    tmp_path: Path,
) -> tuple[OptimizationProblem, dict[str, SystemProjectV2], Path, Path, dict[str, Any]]:
    source = project(cable_document())
    construction = source.scenarios[0].system.cable_assemblies[0].construction
    catalog_document: dict[str, Any] = {
        "manifest": {
            "catalog_id": "bundled-cable-test",
            "catalog_version": "1.0.0",
            "content_hash": "sha256:" + "0" * 64,
            "source_kind": "bundled",
            "expected_evidence_status": "verified",
            "expected_licensing_status": "approved",
        },
        "records": [
            {
                "record_type": "cable",
                "review_decision": "approved",
                "record": construction.model_dump(mode="json"),
            }
        ],
    }
    catalog_document["manifest"]["content_hash"] = catalog_content_hash(
        catalog_document
    )
    file = tmp_path / "bundled-cable.json"
    file.write_text(json.dumps(catalog_document))
    pin = CatalogManifestReference.model_validate_json(
        json.dumps(catalog_document["manifest"]), strict=True
    )
    option = ConstructionOption(
        option_id="bundled-option",
        construction=RecordReference(
            catalog_id=pin.catalog_id,
            record_id=construction.record_id,
            record_version=construction.record_version,
        ),
        catalog_manifest=pin,
    )
    problem = generated_problem(source, constructions=(option,))
    inputs = {ref(source).project_fingerprint: source}
    source_path = tmp_path / "project.json"
    source_path.write_bytes(canonical_project_json(source))
    return problem, inputs, source_path, file, catalog_document


def test_explicit_bundled_file_seeds_candidate_catalog_resolution(
    tmp_path: Path,
) -> None:
    problem, inputs, source_path, file, _ = _bundled_case(tmp_path)
    key = ("bundled-cable-test", "1.0.0")

    base = load_pinned_bundled_catalogs(problem, inputs, {key: file})
    registry = load_optimization_catalogs(
        problem,
        inputs,
        {next(iter(inputs)): source_path},
        base_registry=base,
    )
    result = evaluate_optimization(problem, inputs, catalog_registry=registry)

    assert result.candidates[0].outcome == "feasible"
    assert result.runs[0].catalog_snapshot


def test_bundled_loader_rejects_missing_extra_and_tampered_files(
    tmp_path: Path,
) -> None:
    problem, inputs, _, file, document = _bundled_case(tmp_path)
    key = ("bundled-cable-test", "1.0.0")
    with pytest.raises(OptimizationCatalogError, match="exact declared pins"):
        load_pinned_bundled_catalogs(problem, inputs, {})
    with pytest.raises(OptimizationCatalogError, match="exact declared pins"):
        load_pinned_bundled_catalogs(
            problem, inputs, {key: file, ("unrequested", "1.0.0"): file}
        )
    document["records"][0]["record"]["origin_note"] = "tampered content"
    file.write_text(json.dumps(document))
    with pytest.raises(OptimizationCatalogError, match="cannot be verified"):
        load_pinned_bundled_catalogs(problem, inputs, {key: file})


def test_bundled_loader_rejects_valid_file_with_different_manifest(
    tmp_path: Path,
) -> None:
    problem, inputs, _, file, document = _bundled_case(tmp_path)
    document["manifest"]["expected_evidence_status"] = "unreviewed"
    document["manifest"]["content_hash"] = catalog_content_hash(document)
    file.write_text(json.dumps(document))

    with pytest.raises(OptimizationCatalogError, match="differs from its pin"):
        load_pinned_bundled_catalogs(
            problem, inputs, {("bundled-cable-test", "1.0.0"): file}
        )


def test_source_catalog_pin_conflict_is_rejected_before_search() -> None:
    document = cable_document()
    source_construction = document["scenarios"][0]["system"]["cable_assemblies"][0][
        "construction"
    ]
    pin = {
        "catalog_id": "shared-cable-catalog",
        "catalog_version": "1.0.0",
        "content_hash": "sha256:" + "a" * 64,
        "source_kind": "bundled",
        "expected_evidence_status": "verified",
        "expected_licensing_status": "approved",
    }
    document["catalog_manifests"] = [pin]
    document["scenarios"][0]["system"]["cable_assemblies"][0]["construction"] = {
        "source_kind": "catalog",
        "catalog_id": pin["catalog_id"],
        "record_id": source_construction["record_id"],
        "record_version": source_construction["record_version"],
    }
    source = project(document)
    conflicting = CatalogManifestReference.model_validate_json(
        json.dumps({**pin, "content_hash": "sha256:" + "b" * 64}), strict=True
    )
    option = ConstructionOption(
        option_id="conflict",
        construction=RecordReference(
            catalog_id=pin["catalog_id"],
            record_id=source_construction["record_id"],
            record_version=source_construction["record_version"],
        ),
        catalog_manifest=conflicting,
    )
    problem = generated_problem(source, constructions=(option,))
    with pytest.raises(OptimizationInputError, match="conflicts with a source catalog"):
        evaluate_optimization(problem, {ref(source).project_fingerprint: source})


def _saved_bundled_study(tmp_path: Path) -> tuple[Path, Path, OptimizationStudy]:
    problem, inputs, source_path, file, _ = _bundled_case(tmp_path)
    key = ("bundled-cable-test", "1.0.0")
    files = {key: file}
    paths = {next(iter(inputs)): source_path}
    base = load_pinned_bundled_catalogs(problem, inputs, files)
    registry = load_optimization_catalogs(problem, inputs, paths, base_registry=base)
    study = run_optimization(
        problem,
        inputs,
        catalog_registry=registry,
        source_paths=paths,
        bundled_catalog_paths=files,
    )
    destination = tmp_path / "study"
    save_optimization_study(destination, study)
    return destination, file, study


def test_portable_study_archives_exact_bundled_bytes_and_replays(
    tmp_path: Path,
) -> None:
    destination, original, study = _saved_bundled_study(tmp_path)
    bytes_before = original.read_bytes()
    original.unlink()
    reopened = load_optimization_study(destination)
    assert reopened.bundled_catalog_paths is not None
    archived = next(iter(reopened.bundled_catalog_paths.values()))
    assert archived.read_bytes() == bytes_before
    assert reopened.source_paths is not None
    base = load_pinned_bundled_catalogs(
        reopened.problem, reopened.input_projects, reopened.bundled_catalog_paths
    )
    registry = load_optimization_catalogs(
        reopened.problem,
        reopened.input_projects,
        reopened.source_paths,
        base_registry=base,
    )
    replay = run_optimization(
        reopened.problem,
        reopened.input_projects,
        catalog_registry=registry,
        source_paths=reopened.source_paths,
        bundled_catalog_paths=reopened.bundled_catalog_paths,
    )
    assert (
        replay.result.candidates[0].objectives == study.result.candidates[0].objectives
    )
    sibling = tmp_path / "repacked"
    save_optimization_study(sibling, reopened)
    assert load_optimization_study(sibling).result == reopened.result


def test_saved_bundled_snapshot_tampering_and_extra_files_are_rejected(
    tmp_path: Path,
) -> None:
    destination, _, _ = _saved_bundled_study(tmp_path)
    reopened = load_optimization_study(destination)
    assert reopened.bundled_catalog_paths is not None
    snapshot = next(iter(reopened.bundled_catalog_paths.values()))
    original = snapshot.read_bytes()
    snapshot.write_bytes(b"{}")
    with pytest.raises(ValueError):
        load_optimization_study(destination)
    snapshot.write_bytes(original)
    extra = destination / "bundled_catalogs" / "extra.json"
    extra.write_bytes(b"{}")
    with pytest.raises(OptimizationBundleError, match="missing or extra"):
        load_optimization_study(destination)


def test_save_inside_loaded_bundle_is_rejected_before_creating_parent(
    tmp_path: Path,
) -> None:
    destination, _, _ = _saved_bundled_study(tmp_path)
    reopened = load_optimization_study(destination)
    nested = destination / "new" / "study"
    with pytest.raises(OptimizationBundleError, match="inside its source"):
        save_optimization_study(nested, reopened)
    assert not nested.parent.exists()
    alias = tmp_path / "alias"
    alias.symlink_to(destination, target_is_directory=True)
    with pytest.raises(OptimizationBundleError, match="inside its source"):
        save_optimization_study(alias / "other" / "study", reopened)
    assert not (destination / "other").exists()
