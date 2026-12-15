"""Exercise the wired path through typed contracts, analysis and result storage."""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from cryoopt import (
    AnalysisRun,
    analysis_run_json,
    analyze_project_bytes,
    catalog_content_hash,
    load_analysis_run,
    load_system_project,
)
from cryoopt.application.load_baseline import baseline_questions, classify_loads
from cryoopt.application.reference_projects import reference_project_bytes
from cryoopt.application.wiring_csv import preview_wiring_csv, resolve_capacity
from cryoopt.contracts.cables import InlineCableRecord
from cryoopt.contracts.capacity import AccountingClass
from cryoopt.contracts.material_records import InlineMaterialRecord

RESOURCES = Path(__file__).resolve().parents[2] / "src/cryoopt/resources"
CABLES, ANCHORS, GEOMETRY, CURVES = (
    RESOURCES / f"wiring_{table}.csv"
    for table in ("cables", "anchors", "geometry", "conductivity")
)
SAMPLES = (CABLES, ANCHORS, GEOMETRY, CURVES)
type Draft = dict[str, Any]


def _sample() -> Draft:
    project: Draft = json.loads(reference_project_bytes("wiring"))
    return project


def _system(draft: Draft) -> Draft:
    system: Draft = draft["scenarios"][0]["system"]
    return system


def _write(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    return path


def test_preview_then_run_and_reopen_with_custom_cable() -> None:
    draft = _sample()
    preview = preview_wiring_csv(draft, "baseline", *SAMPLES)
    assert draft == _sample()
    assert preview.scenario_id == "baseline"
    assert draft["scenarios"][1] == preview.draft["scenarios"][1]
    assert "spare-pairs" in preview.summary
    assert "mxc (1.7 m)" in preview.summary
    assert "example-alloy" in preview.summary
    assert preview.draft["model_policy"]["model_versions"]["SM-CBL-001"] == "1.0.0"
    data = json.dumps(preview.draft).encode()
    project = load_system_project(data)
    (cable,) = project.scenarios[0].system.cable_assemblies
    assert cable.count == 2
    assert isinstance(cable.construction, InlineCableRecord)
    assert cable.construction.origin_note == "Synthetic dimensions"
    part, _ = cable.construction.constituents
    assert isinstance(part.material, InlineMaterialRecord)
    assert part.material.source_conditions == ("For this example only",)
    assert part.cross_section.to_si("m^2") == pytest.approx(1e-8)
    run = analyze_project_bytes(data, scenario_id=preview.scenario_id)
    assert isinstance(run, AnalysisRun)
    (result,) = run.cable_results
    assert len(result.contribution_ids) == 5
    assert result.trade is not None
    assert result.trade.mass_kg == pytest.approx(2 * 2 * 1e-8 * 8100 * 1.7)
    assert load_analysis_run(analysis_run_json(run)) == run


def test_existing_construction_and_partial_draft(tmp_path: Path) -> None:
    scenario: Draft = {
        "scenario_id": "target",
        "system": {"nodes": _system(_sample())["nodes"]},
    }
    for node in scenario["system"]["nodes"]:
        node.pop("capacity", None)
    partial: Draft = {"scenarios": [scenario]}
    first = preview_wiring_csv(partial, "target", *SAMPLES)
    first.draft["scenarios"].append(
        {
            "scenario_id": "another",
            "system": {
                "nodes": deepcopy(scenario["system"]["nodes"]),
            },
        }
    )
    second = preview_wiring_csv(first.draft, "another", CABLES, ANCHORS)
    assert second.draft["scenarios"][1]["system"] == _system(first.draft)
    assert "cable_assemblies" not in scenario["system"]
    cables = _write(
        tmp_path / "second.csv", CABLES.read_text().replace("spare", "extra")
    )
    anchors = _write(
        tmp_path / "route.csv", ANCHORS.read_text().replace("spare", "extra")
    )
    both = preview_wiring_csv(first.draft, "target", cables, anchors)
    assert [item["cable_id"] for item in _system(both.draft)["cable_assemblies"]] == [
        "spare-pairs",
        "extra-pairs",
    ]


def test_v1_reuse_material_and_match_analytical_load(tmp_path: Path) -> None:
    draft = json.loads(reference_project_bytes())
    routes = _write(
        tmp_path / "route.csv",
        "cable_id,stage_id,distance_m\nspare-pairs,ambient,0\nspare-pairs,stage-4k,1\n",
    )
    parts = _write(
        tmp_path / "geometry.csv",
        "construction_id,template_id,constituent_id,multiplicity,area_mm2,"
        "material_id,source,conditions\n"
        "example-pair,custom-composite,wire,2,1,synthetic-support-k,Fixture,Ideal\n",
    )
    result = preview_wiring_csv(draft, "baseline", CABLES, routes, parts)
    run = analyze_project_bytes(json.dumps(result.draft).encode())
    assert isinstance(run, AnalysisRun)
    assert run.run_schema_version == 1
    added = 2 * 2 * 1e-6 * 0.1 * (300 - 4)
    assert run.stage_balances[0].cooling_required_w == pytest.approx(0.004 + added)
    assert run.cable_results[0].trade is not None
    assert run.cable_results[0].trade.mass_kg is None


@pytest.mark.parametrize(
    ("table", "before", "after", "error"),
    [
        (CABLES, ",2,", ",0,", "Line 2, count"),
        (CABLES, ",2,", ",1.5,", "Line 2, count"),
        (CABLES, "spare-pairs", "mxc", "Line 2, cable_id"),
        (ANCHORS, ",50k,", ",absent,", "Line 3, stage_id"),
        (ANCHORS, ",50k,", ",ambient,", "Line 3, stage_id"),
        (ANCHORS, "0.4", "0.9", "Line 4, distance_m"),
        (ANCHORS, "0.4", "-1", "Line 3, distance_m"),
        (
            ANCHORS,
            ",50k,0.4\nspare-pairs,4k,",
            ",4k,0.4\nspare-pairs,50k,",
            "Line 4, stage_id.*descend",
        ),
        (GEOMETRY, "twisted-pair", "flexible-coax", "Line 2, constituent_id"),
        (GEOMETRY, "twisted-pair", "made-up", "Line 2, template_id"),
        (GEOMETRY, ",0.01,", ",-1,", "Line 2, area_mm2"),
        (GEOMETRY, ",1,", ",0,", "Line 2, multiplicity"),
        (GEOMETRY, "8100", "nan", "Line 2, density_kg_m3"),
        (GEOMETRY, "conductor-b", "conductor-a", "Line 3, constituent_id"),
        (GEOMETRY, "Synthetic dimensions", "", "Line 2, source"),
        (CURVES, "0.01,", "0,", "Line 2, temperature_K:"),
        (CURVES, "300,", "299,", "Line 2, stage_id.*example-alloy.*300 K"),
        (CURVES, "0.001", "0", "Line 2, conductivity_W_per_m_K"),
        (CURVES, ",0.02,", ",0.01,", "Line 3, temperature_K"),
        (CURVES, "example-alloy", "unused", "Line 2, material_id"),
    ],
)
def test_wiring_bad_field_does_not_apply_partial_changes(
    table: Path, before: str, after: str, error: str, tmp_path: Path
) -> None:
    draft = _sample()
    changed = _write(tmp_path / table.name, table.read_text().replace(before, after))
    paths = tuple(changed if path == table else path for path in SAMPLES)
    with pytest.raises(ValueError, match=error):
        preview_wiring_csv(draft, "baseline", *paths)
    assert draft == _sample()


def test_incomplete_and_ambiguous_data_have_actionable_errors(tmp_path: Path) -> None:
    draft = _sample()
    with pytest.raises(ValueError, match=r"Line 2, construction_id.*geometry"):
        preview_wiring_csv(draft, "baseline", CABLES, ANCHORS)
    with pytest.raises(ValueError, match=r"Line 2, material_id.*conductivity"):
        preview_wiring_csv(draft, "baseline", CABLES, ANCHORS, GEOMETRY)
    header, _, _, rest = CURVES.read_text().split("\n", 3)
    narrow = _write(tmp_path / "narrow.csv", header + "\n" + rest)
    with pytest.raises(ValueError, match=r"Line 7, stage_id.*example-alloy.*0.02 K"):
        preview_wiring_csv(draft, "baseline", CABLES, ANCHORS, GEOMETRY, narrow)
    partial = _write(tmp_path / "geometry.csv", GEOMETRY.read_text().rsplit("\n", 2)[0])
    with pytest.raises(ValueError, match=r"Line 2, constituent_id.*conductor-b"):
        preview_wiring_csv(draft, "baseline", CABLES, ANCHORS, partial, CURVES)
    one = _write(
        tmp_path / "anchors.csv", "cable_id,stage_id,distance_m\nspare-pairs,mxc,0"
    )
    with pytest.raises(ValueError, match=r"Line 2, cable_id.*two anchors"):
        preview_wiring_csv(draft, "baseline", CABLES, one, GEOMETRY, CURVES)
    result = preview_wiring_csv(draft, "baseline", *SAMPLES)
    other = deepcopy(_system(result.draft)["cable_assemblies"][0])
    other["construction"]["subject"] = "Conflicting construction"
    other["cable_id"] = "second"
    _system(result.draft)["cable_assemblies"].append(other)
    with pytest.raises(ValueError, match=r"Line 2, construction_id.*Ambiguous"):
        preview_wiring_csv(result.draft, "alternate-wiring", CABLES, ANCHORS)


def test_one_baseline_choice_per_cable_at_each_incremental_stage() -> None:
    draft = _sample()
    for node in _system(draft)["nodes"][1:3]:
        cap = node["capacity"]
        cap["record"]["capacity_basis"] = "incremental_external_load"
        cap["contribution_accounting"] = {
            f"budget-{node['node_id']}": "included_in_source_baseline"
        }
    preview = preview_wiring_csv(draft, "baseline", *SAMPLES)
    questions = baseline_questions(preview, before=draft)
    assert [(item.stage_id, item.owner_id) for item in questions] == [
        ("50k", "spare-pairs"),
        ("4k", "spare-pairs"),
    ]
    answers = {
        questions[0]: AccountingClass.INCLUDED_IN_SOURCE_BASELINE,
        questions[1]: AccountingClass.INCREMENTAL_EXTERNAL,
    }
    result = classify_loads(preview, questions, answers)
    run = analyze_project_bytes(
        json.dumps(result.draft).encode(), scenario_id="baseline"
    )
    assert isinstance(run, AnalysisRun)
    stages = {stage.stage_id: stage for stage in run.stage_balances}
    assert stages["50k"].capacity_required_w == 0.0
    load = stages["4k"].cooling_required_w
    assert load is not None
    assert stages["4k"].capacity_required_w == pytest.approx(load - 0.5)


def test_catalog_references_are_preserved_and_verified(tmp_path: Path) -> None:
    draft = _sample()
    system = _system(preview_wiring_csv(draft, "baseline", *SAMPLES).draft)
    construction = system["cable_assemblies"][0]["construction"]
    material = construction["constituents"][0]["material"]
    capacity = system["nodes"][1]["capacity"]["record"]
    for part in construction["constituents"]:
        part["material"] = _ref(material)
    manifest = {
        "catalog_id": "dataset",
        "catalog_version": "1",
        "content_hash": "sha256:" + "0" * 64,
        "source_kind": "project_relative",
        "resource_path": "catalog.json",
        "expected_evidence_status": "unreviewed",
        "expected_licensing_status": "user_supplied",
    }
    catalog: Draft = {
        "manifest": manifest,
        "records": [
            {"record_type": kind, "review_decision": "pending", "record": record}
            for kind, record in (
                ("cable", construction),
                ("capacity", capacity),
                ("material", material),
            )
        ],
    }
    manifest["content_hash"] = catalog_content_hash(catalog)
    draft["catalog_manifests"] = [manifest]
    project = tmp_path / "project.json"
    path = _write(tmp_path / "catalog.json", json.dumps(catalog))
    cables = _write(
        tmp_path / "table.csv",
        "cable_id,count,construction_id,catalog_id,record_version\n"
        "spare-pairs,2,example-pair,dataset,1.0.0",
    )
    with pytest.raises(ValueError, match="Save the project"):
        preview_wiring_csv(draft, "baseline", cables, ANCHORS)
    result = preview_wiring_csv(
        draft, "baseline", cables, ANCHORS, project_path=project
    )
    assert _system(result.draft)["cable_assemblies"][0]["construction"] == _ref(
        construction
    )
    assert (
        resolve_capacity(draft, _ref(capacity), project).record_id
        == capacity["record_id"]
    )
    run = analyze_project_bytes(
        json.dumps(result.draft).encode(), source_path=project, scenario_id="baseline"
    )
    assert isinstance(run, AnalysisRun)
    assert len(run.catalog_snapshot) == 2
    material["subject"] = "Modified data"
    _write(path, json.dumps(catalog))
    with pytest.raises(ValueError, match=r"Line 2, construction_id.*hash"):
        preview_wiring_csv(draft, "baseline", cables, ANCHORS, project_path=project)


def _ref(item: Draft) -> Draft:
    return {
        "source_kind": "catalog",
        "catalog_id": "dataset",
        "record_id": item["record_id"],
        "record_version": item["record_version"],
    }
