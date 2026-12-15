"""Stage inputs through measurement imports and the normal analysis path."""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from cryoopt import (
    AnalysisRun,
    analysis_run_json,
    analyze_project_bytes,
    load_analysis_run,
)
from cryoopt.application.heater_sweep import preview_sweep
from cryoopt.application.reference_projects import reference_project_bytes
from cryoopt.application.temperature_csv import preview_temperatures
from cryoopt.application.wiring_csv import preview_wiring_csv
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.status import CalculationStatus

ROOT = Path(__file__).resolve().parents[2]
RESOURCES = ROOT / "src/cryoopt/resources"
UPDATE = RESOURCES / "stage_temperatures.csv"
ADD = RESOURCES / "add_stages.csv"
WIRING = tuple(
    RESOURCES / f"wiring_{name}.csv"
    for name in ("cables", "anchors", "geometry", "conductivity")
)
type Draft = dict[str, Any]


def _sample() -> Draft:
    project: Draft = json.loads(reference_project_bytes("wiring"))
    return project


def _nodes(project: Draft) -> dict[str, Draft]:
    return {
        node["node_id"]: node for node in project["scenarios"][0]["system"]["nodes"]
    }


def _csv(directory: Path, table: str) -> Path:
    path = directory / "temperatures.csv"
    path.write_text(table, encoding="utf-8")
    return path


def _run(draft: Draft, key: str = "baseline") -> AnalysisRun:
    run = analyze_project_bytes(json.dumps(draft).encode(), scenario_id=key)
    assert isinstance(run, AnalysisRun)
    return run


def test_millikelvin_csv_matches_manual_kelvin_run() -> None:
    project = _sample()
    preview = preview_temperatures(project, "baseline", UPDATE)
    assert preview.scenario_id == "baseline"
    assert "20.05 mK" in preview.summary
    assert _nodes(preview.draft)["mxc"]["temperature"] == {
        "unit": "mK",
        "value": 20.05,
    }
    assert project == _sample()
    assert preview.draft["scenarios"][1] == project["scenarios"][1]
    manual = deepcopy(project)
    nodes = _nodes(manual)
    nodes["mxc"]["temperature"] = {"unit": "K", "value": 0.02005}
    nodes["cold-plate"]["temperature"] = {"unit": "K", "value": 0.1005}
    expected, actual = _run(manual), _run(preview.draft)
    assert actual.input.input_fingerprint == expected.input.input_fingerprint
    assert actual.stage_balances == expected.stage_balances
    assert actual.result_fingerprint == expected.result_fingerprint
    assert load_analysis_run(analysis_run_json(actual)) == actual


def test_add_stages_to_blank_and_measurement_only_drafts() -> None:
    blank = preview_temperatures({"schema_version": 1}, "", ADD, add=True)
    assert blank.scenario_id == "nominal"
    assert _nodes(blank.draft)["ambient"]["role"] == "boundary_reservoir"
    assert _nodes(blank.draft)["50k"]["name"] == "Radiation shield"

    initial = preview_sweep(RESOURCES / "heater_mxc.csv")
    key = initial.scenario_id
    stages = preview_temperatures(initial.draft, key, ADD, add=True)
    assert set(_nodes(initial.draft)) == {"mxc"}
    assert _nodes(stages.draft)["mxc"] == _nodes(initial.draft)["mxc"]
    routes = preview_wiring_csv(stages.draft, key, *WIRING)
    partial = _run(routes.draft, key)
    assert partial.status.calculation_status == CalculationStatus.INCOMPLETE
    assert isinstance(partial, AnalysisRunV2)
    assert partial.study_results.fit == initial.result
    # Supply the intended operating point and independently specified total lift.
    final = preview_temperatures(routes.draft, key, UPDATE).draft
    for stage, item in _nodes(_sample()).items():
        if "capacity" in item:
            _nodes(final)[stage]["capacity"] = item["capacity"]
    final["model_policy"]["model_versions"]["SM-CAP-001"] = "1.0.0"
    run = _run(final, key)
    assert run.status.calculation_status == CalculationStatus.COMPLETE
    assert isinstance(run, AnalysisRunV2)
    assert run.study_results.fit == initial.result
    assert len(run.cable_results) == 1
    assert load_analysis_run(analysis_run_json(run)) == run


@pytest.mark.parametrize(
    ("table", "error"),
    [
        ("stage_id,temperature_K,temperature_mK\nmxc,0.02,20", "Line 1"),
        ("stage_id,temperature_K\nmxc,0.02\nmxc,0.02", "Line 3, stage_id"),
        ("stage_id,temperature_K\nmxc,0.02\nabsent,55", "Line 3, stage_id"),
        ("stage_id,temperature_K\nM!X,0.02", "Line 2, stage_id"),
        ("stage_id,temperature_K\nmxc,NaN", "Line 2, temperature_K"),
        ("stage_id,temperature_K\nmxc,inf", "Line 2, temperature_K"),
        ("stage_id,temperature_K\nmxc,-1", "Line 2, temperature_K"),
        ("stage_id,temperature_mK\nmxc,0", "Line 2, temperature_mK"),
        ("stage_id,temperature_mK\nmxc,21", "Line 2, temperature_mK.*cooling curve"),
    ],
)
def test_temperature_error_preserves_input(
    tmp_path: Path, table: str, error: str
) -> None:
    draft = _sample()
    with pytest.raises(ValueError, match=error):
        preview_temperatures(draft, "baseline", _csv(tmp_path, table))
    assert draft == _sample()


@pytest.mark.parametrize(
    ("row", "field"),
    [
        ("mxc,New,refrigerated_stage,4", "stage_id"),
        ("microwave,New,refrigerated_stage,4", "stage_id"),
        ("extra,,refrigerated_stage,4", "name"),
        ("extra,New,unknown,4", "role"),
    ],
)
def test_add_stage_checks_role_name_and_global_ids(
    tmp_path: Path, row: str, field: str
) -> None:
    path = _csv(tmp_path, f"stage_id,name,role,temperature_K\n{row}")
    with pytest.raises(ValueError, match=f"Line 2, {field}"):
        preview_temperatures(_sample(), "baseline", path, add=True)


def test_partial_capacity_and_pinned_capacity_data(tmp_path: Path) -> None:
    draft = _sample()
    record = _nodes(draft)["mxc"]["capacity"]["record"]
    del record["source_conditions"]
    record["capacity_model"] = {
        "model_kind": "pchip_table",
        "knots": [
            {
                "temperature": {"value": t, "unit": "mK"},
                "capacity": {"value": power, "unit": "uW"},
            }
            for t, power in [(19, 3), (20, 4)]
        ],
    }
    edge = _csv(tmp_path, "stage_id,temperature_K\nmxc,0.019")
    preview_temperatures(draft, "baseline", edge)
    with pytest.raises(ValueError, match=r"Line 2, temperature_mK.*cooling curve"):
        preview_temperatures(draft, "baseline", UPDATE)

    project = ROOT / "examples/golden/gld_009/project.json"
    catalog_case = json.loads(project.read_text(encoding="utf-8"))
    key = catalog_case["scenarios"][0]["scenario_id"]
    path = _csv(tmp_path, "stage_id,temperature_K\nstage-4k,4.1")
    preview_temperatures(catalog_case, key, path, project_path=project)
    too_warm = _csv(tmp_path, "stage_id,temperature_K\nstage-4k,5")
    with pytest.raises(ValueError, match=r"Line 2, temperature_K.*cooling curve"):
        preview_temperatures(catalog_case, key, too_warm, project_path=project)


def test_check_changed_route_after_all_rows_even_in_partial_draft(
    tmp_path: Path,
) -> None:
    draft = preview_wiring_csv(_sample(), "baseline", *WIRING).draft
    for node in _nodes(draft).values():
        node.pop("capacity", None)
    del draft["scenarios"][0]["system"]["cable_assemblies"][0]["construction"][
        "subject"
    ]
    # Changing 4k first would momentarily violate anchor order until 50k changes.
    updated = preview_temperatures(
        draft,
        "baseline",
        _csv(tmp_path, "stage_id,temperature_mK\n4k,60000\n50k,70000"),
    )
    assert _nodes(updated.draft)["4k"]["temperature"]["value"] == 60000
    unordered = _csv(tmp_path, "stage_id,temperature_K\n4k,50")
    with pytest.raises(ValueError, match=r"Line 2, temperature_K.*descend"):
        preview_temperatures(draft, "baseline", unordered)
    too_cold = _csv(tmp_path, "stage_id,temperature_mK\nmxc,9")
    with pytest.raises(ValueError, match=r"Line 2, temperature_mK.*example-alloy"):
        preview_temperatures(draft, "baseline", too_cold)
