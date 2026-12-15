"""Check the material records supplied with the SC-086 data."""

import json
from pathlib import Path

import pytest

from cryoopt.application.analyze_project import (
    analyze_project_bytes,
    analyze_project_file,
)
from cryoopt.catalogs import load_raicu_sc086_materials
from cryoopt.cli.app import main
from cryoopt.contracts.catalog import RecordReference
from cryoopt.contracts.material_records import (
    InlineMaterialRecord,
    TabulatedConductivity,
    conductivity_domain_contains,
)
from cryoopt.contracts.provenance import ReviewDecision
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.validation import ValidationReport

_GOLDEN = Path(__file__).resolve().parents[2] / "examples/golden/gld_002/project.json"


def test_raicu_seed_has_only_bounded_measured_conductor_records() -> None:
    registry = load_raicu_sc086_materials()
    assert len(registry.snapshots) == 1
    snapshot = registry.snapshots[0]
    assert snapshot.manifest.catalog_id == "raicu-2025-sc086-conductor-materials"
    assert snapshot.manifest.expected_evidence_status == "unreviewed"
    assert snapshot.manifest.expected_licensing_status == "approved"
    assert len(snapshot.records) == 2
    assert all(
        entry.review_decision is ReviewDecision.PENDING for entry in snapshot.records
    )

    expected = {
        "sc086-silver-coated-inner-conductor": (
            28,
            2.217600659,
            292.6994447,
            6.956206036,
            89.0238384,
        ),
        "sc086-c7150-outer-conductor": (
            175,
            1.990086814,
            297.6816905,
            0.228846589,
            39.24319567,
        ),
    }
    for record_id, (count, low_k, high_k, first_k, last_k) in expected.items():
        record = registry.resolve(
            snapshot.manifest,
            RecordReference(
                catalog_id=snapshot.manifest.catalog_id,
                record_id=record_id,
                record_version="1.0.0",
            ),
            InlineMaterialRecord,
        )
        assert isinstance(record.conductivity_model, TabulatedConductivity)
        assert len(record.conductivity_model.knots) == count
        assert record.conductivity_model.knots[0].conductivity.value == first_k
        assert record.conductivity_model.knots[-1].conductivity.value == last_k
        assert conductivity_domain_contains(record, low_k, high_k)
        assert not conductivity_domain_contains(record, low_k - 0.001, high_k)
        assert not conductivity_domain_contains(record, low_k, high_k + 0.001)
        assert record.provenance is not None
        assert record.provenance.license is not None
        assert record.provenance.license.identifier == "CC-BY-4.0"
        assert record.provenance.license.redistribution == "allowed"
        assert any(
            source.persistent_id == "doi:10.5281/zenodo.15238914"
            for source in record.provenance.citations
        )


def test_seed_resolves_in_bounded_custom_construction_without_extrapolation(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    registry = load_raicu_sc086_materials()
    manifest = registry.snapshots[0].manifest
    document = json.loads(_GOLDEN.read_text(encoding="utf-8"))
    document["schema_version"] = 2
    document["catalog_manifests"] = [manifest.model_dump(mode="json")]
    scenario = document["scenarios"][0]
    document["scenarios"] = [scenario]
    system = scenario["system"]
    system["nodes"] = [
        node for node in system["nodes"] if node["node_id"] != "stage-100mk"
    ]
    system["nodes"][0]["temperature"]["value"] = 250.0
    cable = system["cable_assemblies"][0]
    cable["anchors"] = cable["anchors"][:3]
    for constituent, record_id in zip(
        cable["construction"]["constituents"],
        ("sc086-silver-coated-inner-conductor", "sc086-c7150-outer-conductor"),
        strict=True,
    ):
        constituent["material"] = {
            "source_kind": "catalog",
            "catalog_id": manifest.catalog_id,
            "record_id": record_id,
            "record_version": "1.0.0",
        }

    within = analyze_project_bytes(
        json.dumps(document).encode(),
        scenario_id=scenario["scenario_id"],
        catalog_registry=registry,
    )
    assert isinstance(within, AnalysisRunV2)
    assert {item.record_id for item in within.catalog_snapshot} == {
        "sc086-silver-coated-inner-conductor",
        "sc086-c7150-outer-conductor",
    }

    project_path = tmp_path / "seed-project.json"
    project_path.write_text(json.dumps(document), encoding="utf-8")
    assert isinstance(
        analyze_project_file(project_path, scenario_id=scenario["scenario_id"]),
        AnalysisRunV2,
    )
    assert (
        main(
            [
                "analyze",
                str(project_path),
                "--scenario",
                scenario["scenario_id"],
                "--compact",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["run_schema_version"] == 2

    mismatched = json.loads(project_path.read_text(encoding="utf-8"))
    mismatched["catalog_manifests"][0]["content_hash"] = "sha256:" + "0" * 64
    project_path.write_text(json.dumps(mismatched), encoding="utf-8")
    rejected = analyze_project_file(project_path, scenario_id=scenario["scenario_id"])
    assert isinstance(rejected, ValidationReport)
    assert any(item.code == "CAT_MANIFEST_MISMATCH" for item in rejected.diagnostics)

    system["nodes"][0]["temperature"]["value"] = 300.0
    outside = analyze_project_bytes(
        json.dumps(document).encode(),
        scenario_id=scenario["scenario_id"],
        catalog_registry=registry,
    )
    assert isinstance(outside, ValidationReport)
    assert any(
        item.code == "CAT_RESOLVED_PROJECT_INVALID" for item in outside.diagnostics
    )
