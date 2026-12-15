"""Heat-source imports use the same ledger and capacity accounting as manual entry."""

import json
from copy import deepcopy
from importlib.resources import files
from pathlib import Path

import pytest

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.heat_csv import preview_heat_loads
from cryoopt.application.load_baseline import baseline_questions, classify_loads
from cryoopt.application.sweep_draft import Draft
from cryoopt.contracts.capacity import AccountingClass
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.gui.project_session import ProjectSession
from cryoopt.io.run_json import analysis_run_json, load_analysis_run

RESOURCES = files("cryoopt").joinpath("resources")
INCLUDED = AccountingClass.INCLUDED_IN_SOURCE_BASELINE
ADDED = AccountingClass.INCREMENTAL_EXTERNAL


@pytest.fixture
def sample(tmp_path: Path) -> Path:
    path = tmp_path / "heat.csv"
    path.write_bytes(RESOURCES.joinpath("heat_loads.csv").read_bytes())
    return path


@pytest.fixture
def wiring() -> Draft:
    project: Draft = json.loads(
        RESOURCES.joinpath("wiring_example.v2.json").read_bytes()
    )
    return project


def _manual(wiring: Draft) -> Draft:
    """Enter sample values as SI quantities independently of the CSV reader."""
    document = deepcopy(wiring)
    local = {"receiving_stage_id": "mxc", "category": "payload"}
    circuit = {
        "deposition": [{"stage_id": "4k", "fraction": 1}],
        "origin_kind": "engineering_assumption",
    }
    document["model_policy"]["model_versions"]["SM-ELC-001"] = "1.0.0"
    document["scenarios"][0]["system"]["heat_sources"].extend(
        [
            {
                **local,
                "kind": "fixed",
                "source_id": "sample-fixed",
                "power": {"value": 50e-9, "unit": "W"},
                "origin_kind": "engineering_assumption",
                "source_note": "Synthetic budget (conditions: Nominal)",
            },
            {
                **local,
                "kind": "empirical",
                "source_id": "sample-measured",
                "power": {"value": 20e-9, "unit": "W"},
                "origin_kind": "measured",
                "source_note": "Synthetic thermometer",
                "validity_conditions": ["Steady state"],
            },
            {
                **local,
                "kind": "counted_empirical",
                "source_id": "sample-lines",
                "power_per_line": {"value": 2e-9, "unit": "W"},
                "count": 8,
                "origin_kind": "sourced_estimate",
                "source_note": "Synthetic wiring",
                "validity_conditions": ["Identical lines"],
            },
            {
                "kind": "measured_real_power",
                "source_id": "sample-meter",
                "average_power": {"value": 100e-9, "unit": "W"},
                "deposition": [
                    {"stage_id": "4k", "fraction": 0.75},
                    {"stage_id": "mxc", "fraction": 0.25},
                ],
                "origin_kind": "measured",
                "source_note": "Synthetic meter (conditions: Average over full cycle)",
            },
            {
                **circuit,
                "kind": "dc_i2r",
                "source_id": "sample-resistor",
                "current": {"value": 0.002, "unit": "A"},
                "resistance": {"value": 10, "unit": "ohm"},
                "duty_factor": 0.5,
                "source_note": "Synthetic circuit (conditions: 50 percent duty)",
            },
            {
                **circuit,
                "kind": "dc_vi",
                "source_id": "sample-bias",
                "current": {"value": 0.001, "unit": "A"},
                "voltage": {"value": 1, "unit": "V"},
                "duty_factor": 1,
                "source_note": "Synthetic supply (conditions: Continuous bias)",
            },
        ]
    )
    return document


def _run(document: Draft) -> AnalysisRunV2:
    run = analyze_project_bytes(json.dumps(document).encode(), scenario_id="baseline")
    assert isinstance(run, AnalysisRunV2)
    return run


def test_sample_equals_manual_entry_and_single_undo(
    sample: Path, wiring: Draft
) -> None:
    before = deepcopy(wiring)
    preview = preview_heat_loads(wiring, "baseline", sample)
    assert wiring == before
    assert preview.scenario_id == "baseline"
    assert "8 x 2 nW" in preview.summary
    assert "4k:0.75|mxc:0.25" in preview.summary
    assert baseline_questions(preview, before=wiring) == ()
    assert preview.draft["scenarios"][1] == wiring["scenarios"][1]
    session = ProjectSession(wiring)
    assert session.edit(preview.draft)
    imported = _run(session.draft)
    entered = _run(_manual(wiring))
    assert imported.input.input_fingerprint == entered.input.input_fingerprint
    assert imported.contributions == entered.contributions
    assert imported.stage_balances == entered.stage_balances
    assert imported.result_fingerprint == entered.result_fingerprint
    assert session.undo() and session.draft == wiring and not session.can_undo
    assert session.redo() and session.draft == preview.draft


def _incremental(wiring: Draft) -> None:
    system = wiring["scenarios"][0]["system"]
    for node in system["nodes"]:
        if node["node_id"] in {"4k", "mxc"}:
            capacity = node["capacity"]
            capacity["record"]["capacity_basis"] = "incremental_external_load"
            capacity["contribution_accounting"] = {
                source["source_id"]: INCLUDED.value
                for source in system["heat_sources"]
                if source["receiving_stage_id"] == node["node_id"]
            }


def test_baseline_membership_is_per_stage_and_counted_once(
    sample: Path, wiring: Draft
) -> None:
    _incremental(wiring)
    preview = preview_heat_loads(wiring, "baseline", sample)
    questions = baseline_questions(preview, before=wiring)
    assert all(item.baseline_id == "synthetic-wiring" for item in questions)
    assert {(item.stage_id, item.owner_id) for item in questions} == {
        ("4k", "sample-bias"),
        ("4k", "sample-resistor"),
        ("4k", "sample-meter"),
        ("mxc", "sample-fixed"),
        ("mxc", "sample-measured"),
        ("mxc", "sample-lines"),
        ("mxc", "sample-meter"),
    }
    with pytest.raises(ValueError, match="Classify every"):
        classify_loads(preview, questions, {})
    answers = {
        item: INCLUDED
        if item.stage_id == "mxc"
        and item.owner_id in {"sample-measured", "sample-meter"}
        else ADDED
        for item in questions
    }
    adjusted = classify_loads(preview, questions, answers)
    assert baseline_questions(preview, before=wiring) == questions
    assert baseline_questions(adjusted) == ()
    run = load_analysis_run(analysis_run_json(_run(adjusted.draft)))
    stages = {item.stage_id: item for item in run.stage_balances}
    # MXC gross adds 50 + 20 + (8 x 2) + 25 nW. The baseline includes 20 + 25.
    assert stages["mxc"].cooling_required_w == pytest.approx(1.82e-6 + 111e-9)
    assert stages["mxc"].capacity_required_w == pytest.approx(66e-9)
    # At 4 K, the meter's other 75 nW, I²R at half duty, and VI are all new.
    added = 75e-9 + 0.002**2 * 10 * 0.5 + 0.001 * 1
    assert stages["4k"].cooling_required_w == pytest.approx(0.5 + added)
    assert stages["4k"].capacity_required_w == pytest.approx(added)
    split = {
        c.receiving_stage_id: c.capacity_accounting[0].accounting_class
        for c in run.contributions
        if c.owner_id == "sample-meter"
    }
    assert split == {"4k": ADDED, "mxc": INCLUDED}


def test_reused_id_cannot_inherit_a_deleted_owners_classification(
    sample: Path, wiring: Draft
) -> None:
    _incremental(wiring)
    mxc = wiring["scenarios"][0]["system"]["nodes"][-1]
    mxc["capacity"]["contribution_accounting"]["sample-lines"] = INCLUDED.value
    preview = preview_heat_loads(wiring, "baseline", sample)
    questions = baseline_questions(preview, before=wiring)
    assert any(item.owner_id == "sample-lines" for item in questions)
    edited = classify_loads(preview, questions, dict.fromkeys(questions, ADDED))
    assert baseline_questions(edited) == ()
    result = _run(edited.draft)
    stage = next(item for item in result.stage_balances if item.stage_id == "mxc")
    assert stage.capacity_required_w == pytest.approx(111e-9)


def test_incomplete_draft_allows_loads_but_rejects_ambiguous_targets(
    sample: Path,
) -> None:
    nodes = [{"node_id": key, "role": "refrigerated_stage"} for key in ("mxc", "4k")]
    draft = {"scenarios": [{"scenario_id": "partial", "system": {"nodes": nodes}}]}
    imported = preview_heat_loads(draft, "partial", sample).draft
    assert len(imported["scenarios"][0]["system"]["heat_sources"]) == 6
    assert imported["model_policy"]["model_versions"] == {
        "SM-FIX-001": "1.0.0",
        "SM-CNT-001": "1.0.0",
        "SM-ELC-001": "1.0.0",
    }
    nodes.append({"node_id": "mxc", "role": "boundary_reservoir"})
    with pytest.raises(ValueError, match="Line 2, stage_id"):
        preview_heat_loads(draft, "partial", sample)


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ("sample-bias", "sample-fixed", "Line 7, source_id"),
        ("sample-resistor", "budget-mxc", "Line 6, source_id"),
        ("sample-lines", "ambient", "Line 4, source_id"),
        ("fixed,mxc", "fixed,ambient", "Line 2, stage_id"),
        ("20,nW", "nan,nW", "Line 3, power"),
        ("20,nW", "-1,nW", "Line 3, power"),
        ("20,nW", "20,mK", "Line 3, unit"),
        ("nW,8", "nW,0", "(?s)Line 4, .*count"),
        ("nW,8", "nW,2.5", "Line 4, count"),
        ("mxc:0.25", "mxc:0.5", "Line 5, .*stage_id"),
        ("mxc:0.25", "4k:0.25", "Line 5, .*stage_id"),
        ("mxc:0.25", "unknown:0.25", "Line 5, stage_id"),
        ("Steady state", "", "Line 3, conditions"),
        ("Synthetic meter", "", "Line 5, source"),
        ("1,mA,1,V", "1,mA,1,K", "Line 7, voltage_unit"),
        ("10,ohm,0.5", "10,ohm,1.1", "(?s)Line 6, .*duty_factor"),
        ("kind,stage_id", "kind,kind", "Line 1"),
        ("source_id,kind", "part_id,kind", "Line 1.*source_id"),
        ("sample-bias,", "sample-bias,extra,", "Line 7"),
    ],
)
def test_bad_cells_abort_the_entire_import(
    sample: Path, wiring: Draft, old: str, new: str, error: str
) -> None:
    original = deepcopy(wiring)
    text = sample.read_text()
    assert old in text
    sample.write_text(text.replace(old, new))
    with pytest.raises(ValueError, match=error):
        preview_heat_loads(wiring, "baseline", sample)
    assert wiring == original


@pytest.mark.parametrize(
    ("contents", "error"),
    [
        (b"\xff", "UTF-8"),
        (b"", "Line 1"),
        (b"source_id,kind,stage_id,source,conditions\n", "Line 2"),
        (b'source_id,kind,stage_id,source,conditions\n"unclosed\n', "malformed CSV"),
    ],
)
def test_malformed_files_are_rejected(
    sample: Path, wiring: Draft, contents: bytes, error: str
) -> None:
    sample.write_bytes(contents)
    with pytest.raises(ValueError, match=error):
        preview_heat_loads(wiring, "baseline", sample)
