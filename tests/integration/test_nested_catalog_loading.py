import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from tests.unit._typed_fixture import variant_document

from cryoopt import (
    AnalysisRun,
    ScenarioDiff,
    analyze_project_file,
    compare_project_file,
    validate_project_file,
)
from cryoopt.contracts.catalog_file import CatalogFile
from cryoopt.contracts.validation import ValidationStatus
from cryoopt.io.catalog_json import canonical_catalog_json, catalog_content_hash
from cryoopt.io.run_json import analysis_run_json, load_analysis_run


def _write_catalog(
    directory: Path, catalog_id: str, record_type: str, record: dict[str, Any]
) -> dict[str, Any]:
    catalog = CatalogFile.model_validate_json(
        json.dumps(
            {
                "manifest": {
                    "catalog_id": catalog_id,
                    "catalog_version": "1.0.0",
                    "content_hash": "sha256:" + "0" * 64,
                    "source_kind": "project_relative",
                    "resource_path": f"{catalog_id}.json",
                    "expected_evidence_status": "unreviewed",
                    "expected_licensing_status": "approved",
                },
                "records": [
                    {
                        "record_type": record_type,
                        "review_decision": "approved",
                        "record": record,
                    }
                ],
            }
        ),
        strict=True,
    )
    payload = catalog.model_dump(mode="json", exclude_none=True)
    manifest = catalog.manifest.model_copy(
        update={
            "content_hash": catalog_content_hash(payload),
        }
    )
    catalog = catalog.model_copy(update={"manifest": manifest})
    (directory / f"{catalog_id}.json").write_bytes(canonical_catalog_json(catalog))
    return manifest.model_dump(mode="json", exclude_none=True)


def _reference(catalog_id: str, record: dict[str, Any]) -> dict[str, str]:
    return {
        "source_kind": "catalog",
        "catalog_id": catalog_id,
        "record_id": record["record_id"],
        "record_version": record["record_version"],
    }


@pytest.mark.parametrize("direct_dependency", (False, True))
def test_selected_scenario_loads_material_catalog_nested_in_cable(
    reference_bytes: bytes,
    tmp_path: Path,
    direct_dependency: bool,
) -> None:
    document = variant_document(reference_bytes)
    scenario = document["scenarios"][0]
    other = deepcopy(scenario)
    other["scenario_id"] = "other"
    document["scenarios"].append(other)
    cable = scenario["system"]["cable_assemblies"][0]["construction"]
    material = cable["constituents"][0]["material"]
    material_manifest = _write_catalog(tmp_path, "materials", "material", material)
    if direct_dependency:
        other["system"]["thermal_paths"][0]["material"] = _reference(
            "materials", material
        )
    cable["constituents"][0]["material"] = _reference("materials", material)
    cable_manifest = _write_catalog(tmp_path, "cables", "cable", cable)
    scenario["system"]["cable_assemblies"][0]["construction"] = _reference(
        "cables", cable
    )
    document["catalog_manifests"] = [cable_manifest, material_manifest]
    project = tmp_path / "project.json"
    project.write_text(json.dumps(document), encoding="utf-8")

    assert validate_project_file(project).status is ValidationStatus.VALID
    run = analyze_project_file(project, scenario_id=scenario["scenario_id"])

    assert isinstance(run, AnalysisRun)
    assert {entry.catalog_id for entry in run.catalog_snapshot} == {
        "cables",
        "materials",
    }
    assert load_analysis_run(analysis_run_json(run)) == run

    unrelated = dict(
        material_manifest, catalog_id="unused", resource_path="missing.json"
    )
    document["catalog_manifests"].append(unrelated)
    other["system"]["cable_assemblies"][0]["construction"]["constituents"][0][
        "material"
    ] = _reference("unused", material)
    project.write_text(json.dumps(document), encoding="utf-8")
    assert validate_project_file(project).status is ValidationStatus.RESOURCE_ERROR
    assert isinstance(
        analyze_project_file(project, scenario_id=scenario["scenario_id"]), AnalysisRun
    )
    diff = compare_project_file(project, baseline_scenario_id=scenario["scenario_id"])
    assert isinstance(diff, ScenarioDiff)
    assert diff.status.value == "incomplete"
    outcomes = {
        entry.scenario_id: entry.outcome_type for entry in diff.scenario_outcomes
    }
    assert outcomes == {
        scenario["scenario_id"]: "analysis_run",
        "other": "validation_report",
    }
