import json
from dataclasses import FrozenInstanceError

import pytest
from tests.unit._typed_fixture import variant_document

from cryoopt.contracts.catalog import (
    CatalogManifestReference,
    LicensingStatus,
    RecordReference,
    SourceKind,
)
from cryoopt.contracts.heat_sources import FixedHeatSource
from cryoopt.contracts.project import Scenario, SystemProject
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.domain.project import CanonicalObject
from cryoopt.io.run_fingerprints import scientific_payload_fingerprint
from cryoopt.normalization.project import (
    canonical_json_value,
    normalize_scenario_snapshot,
)


def _project(reference_bytes: bytes) -> SystemProject:
    return SystemProject.model_validate_json(reference_bytes)


def _with_scenarios(
    project: SystemProject, scenarios: tuple[Scenario, ...]
) -> SystemProject:
    return project.model_copy(update={"scenarios": scenarios})


def _with_scenarios_unchecked(
    project: SystemProject, scenarios: tuple[Scenario, ...]
) -> SystemProject:
    return SystemProject.model_construct(
        **{
            field: getattr(project, field)
            for field in type(project).model_fields
            if field != "scenarios"
        },
        scenarios=scenarios,
    )


def _fingerprint(snapshot: CanonicalObject) -> str:
    return scientific_payload_fingerprint(canonical_json_value(snapshot))


def test_scenario_snapshot_is_immutable_and_has_explicit_scope(
    reference_bytes: bytes,
) -> None:
    project = _project(reference_bytes)

    snapshot = normalize_scenario_snapshot(project, project, "baseline")

    assert snapshot.project_id == "first-slice"
    assert snapshot.scenario_id == "baseline"
    assert tuple(key for key, _ in snapshot.scientific_content.items) == (
        "catalog_manifests",
        "model_policy",
        "project_id",
        "scenario",
    )
    with pytest.raises(FrozenInstanceError):
        snapshot.__setattr__("scenario_id", "changed")


def test_unrelated_scenario_does_not_change_selected_snapshot(
    reference_bytes: bytes,
) -> None:
    project = _project(reference_bytes)
    baseline = project.scenarios[0]
    alternate = baseline.model_copy(
        update={"scenario_id": "alternate", "name": "Alternate"}
    )
    first = _with_scenarios(project, (baseline, alternate))
    source = alternate.system.heat_sources[0]
    assert isinstance(source, FixedHeatSource)
    changed_source = source.model_copy(
        update={"power": source.power.model_copy(update={"value": 0.004})}
    )
    changed_system = alternate.system.model_copy(
        update={"heat_sources": (changed_source,)}
    )
    changed_alternate = alternate.model_copy(update={"system": changed_system})
    second = _with_scenarios(project, (baseline, changed_alternate))

    first_snapshot = normalize_scenario_snapshot(first, first, "baseline")
    second_snapshot = normalize_scenario_snapshot(second, second, "baseline")

    assert first_snapshot == second_snapshot


def test_unrelated_scenario_model_pin_does_not_change_selected_snapshot(
    reference_bytes: bytes,
) -> None:
    project = _project(reference_bytes)
    baseline = project.scenarios[0]
    alternate = baseline.model_copy(update={"scenario_id": "alternate"})
    original = _with_scenarios(project, (baseline, alternate))
    variant = SystemProject.model_validate_json(
        json.dumps(variant_document(reference_bytes))
    )
    radiation_path = variant.scenarios[0].system.thermal_paths[1]
    changed_system = alternate.system.model_copy(
        update={
            "thermal_paths": (*alternate.system.thermal_paths, radiation_path)
        }
    )
    changed_alternate = alternate.model_copy(update={"system": changed_system})
    versions = dict(project.model_policy.model_versions)
    versions["SM-RAD-001"] = "1.0.0"
    changed_policy = project.model_policy.model_copy(
        update={"model_versions": versions}
    )
    changed = project.model_copy(
        update={
            "scenarios": (baseline, changed_alternate),
            "model_policy": changed_policy,
        }
    )

    first = normalize_scenario_snapshot(original, original, "baseline")
    second = normalize_scenario_snapshot(changed, changed, "baseline")

    assert _fingerprint(first.scientific_content) == _fingerprint(
        second.scientific_content
    )


def test_selected_scenario_change_changes_snapshot(reference_bytes: bytes) -> None:
    project = _project(reference_bytes)
    scenario = project.scenarios[0]
    source = scenario.system.heat_sources[0]
    assert isinstance(source, FixedHeatSource)
    changed_source = source.model_copy(
        update={"power": source.power.model_copy(update={"value": 0.004})}
    )
    changed_system = scenario.system.model_copy(
        update={"heat_sources": (changed_source,)}
    )
    changed = _with_scenarios(
        project, (scenario.model_copy(update={"system": changed_system}),)
    )

    original = normalize_scenario_snapshot(project, project, "baseline")
    modified = normalize_scenario_snapshot(changed, changed, "baseline")

    assert _fingerprint(original.scientific_content) != _fingerprint(
        modified.scientific_content
    )


def test_project_identity_and_scenario_selection_must_align(
    reference_bytes: bytes,
) -> None:
    project = _project(reference_bytes)
    other_project = project.model_copy(update={"project_id": "other-project"})

    with pytest.raises(ValueError, match="project IDs do not match"):
        normalize_scenario_snapshot(project, other_project, "baseline")
    with pytest.raises(ValueError, match="was not found"):
        normalize_scenario_snapshot(project, project, "missing")


def test_duplicate_selection_is_rejected(reference_bytes: bytes) -> None:
    project = _project(reference_bytes)
    duplicate = _with_scenarios_unchecked(
        project, (project.scenarios[0], project.scenarios[0])
    )

    with pytest.raises(ValueError, match=r"source scenario .* is duplicated"):
        normalize_scenario_snapshot(duplicate, project, "baseline")


def test_calculation_selection_must_be_unique(reference_bytes: bytes) -> None:
    project = _project(reference_bytes)
    baseline = project.scenarios[0]
    alternate = baseline.model_copy(update={"scenario_id": "alternate"})
    missing = _with_scenarios_unchecked(project, (alternate,))
    duplicate = _with_scenarios_unchecked(project, (baseline, baseline))

    with pytest.raises(ValueError, match=r"calculation scenario .* was not found"):
        normalize_scenario_snapshot(project, missing, "baseline")
    with pytest.raises(ValueError, match=r"calculation scenario .* is duplicated"):
        normalize_scenario_snapshot(project, duplicate, "baseline")


def test_only_selected_source_catalog_manifests_enter_snapshot(
    reference_bytes: bytes,
) -> None:
    project = _project(reference_bytes)
    first_manifest = _manifest("catalog-a", "a")
    unused_manifest = _manifest("catalog-b", "b")
    source_scenario = _scenario_with_catalog_material(
        project.scenarios[0], "catalog-a"
    )
    source_project = SystemProject.model_construct(
        **{
            field: getattr(project, field)
            for field in type(project).model_fields
            if field not in {"catalog_manifests", "scenarios"}
        },
        catalog_manifests=(unused_manifest, first_manifest),
        scenarios=(source_scenario,),
    )

    snapshot = normalize_scenario_snapshot(source_project, project, "baseline")
    reordered_source = source_project.model_construct(
        **{
            field: getattr(source_project, field)
            for field in type(source_project).model_fields
            if field != "catalog_manifests"
        },
        catalog_manifests=(first_manifest, unused_manifest),
    )
    reordered = normalize_scenario_snapshot(reordered_source, project, "baseline")
    content = dict(snapshot.scientific_content.items)
    manifests = content["catalog_manifests"]

    assert isinstance(manifests, tuple)
    assert len(manifests) == 1
    assert isinstance(manifests[0], CanonicalObject)
    assert dict(manifests[0].items)["catalog_id"] == "catalog-a"
    assert snapshot == reordered


def test_calculation_scenario_must_be_resolved(reference_bytes: bytes) -> None:
    project = _project(reference_bytes)
    manifest = _manifest("catalog-a", "a")
    unresolved = _scenario_with_catalog_material(project.scenarios[0], "catalog-a")
    unresolved_project = SystemProject.model_construct(
        **{
            field: getattr(project, field)
            for field in type(project).model_fields
            if field not in {"catalog_manifests", "scenarios"}
        },
        catalog_manifests=(manifest,),
        scenarios=(unresolved,),
    )

    with pytest.raises(ValueError, match="contains unresolved catalog references"):
        normalize_scenario_snapshot(
            unresolved_project, unresolved_project, "baseline"
        )


def _manifest(catalog_id: str, digest_character: str) -> CatalogManifestReference:
    return CatalogManifestReference(
        catalog_id=catalog_id,
        catalog_version="1.0.0",
        content_hash=f"sha256:{digest_character * 64}",
        source_kind=SourceKind.BUNDLED,
        expected_evidence_status=EvidenceStatus.NOT_ASSESSED,
        expected_licensing_status=LicensingStatus.APPROVED,
    )


def _scenario_with_catalog_material(
    scenario: Scenario, catalog_id: str
) -> Scenario:
    support = scenario.system.thermal_paths[0]
    reference = RecordReference(
        catalog_id=catalog_id,
        record_id="material-record",
        record_version="1.0.0",
    )
    changed_support = support.model_copy(update={"material": reference})
    system = scenario.system.model_copy(update={"thermal_paths": (changed_support,)})
    return scenario.model_copy(update={"system": system})
