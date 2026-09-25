"""A file-backed exact pin exposes the optional seed to both user entry points."""

import json
from copy import deepcopy
from importlib.resources import files
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from tests.conftest import ROOT
from tests.gui.test_main_window import window as window

from cryoopt.cli.app import main
from cryoopt.contracts.diff import DiffStatus
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationStatus
from cryoopt.gui.main_window import MainWindow
from cryoopt.io.diff_json import load_scenario_diff
from cryoopt.io.project_json import load_system_project
from cryoopt.io.run_json import load_analysis_run
from cryoopt.io.validation_json import load_validation_report


def _pinned_project(directory: Path) -> Path:
    document = json.loads((ROOT / "examples/golden/gld_002/project.json").read_text())
    document["scenarios"] = document["scenarios"][:1]
    document["scenarios"][0]["system"]["nodes"][0]["temperature"] = {
        "value": 290.0,
        "unit": "K",
    }
    catalog = json.loads(
        files("cryoopt")
        .joinpath("resources/raicu_sc086_conductors.v1.json")
        .read_text()
    )
    manifest = catalog["manifest"]
    document["catalog_manifests"] = [manifest]
    cable = document["scenarios"][0]["system"]["cable_assemblies"][0]
    cable["anchors"] = cable["anchors"][:3]
    records = [entry["record"] for entry in catalog["records"]]
    for constituent, record in zip(
        cable["construction"]["constituents"], records, strict=True
    ):
        constituent["material"] = {
            "source_kind": "catalog",
            "catalog_id": manifest["catalog_id"],
            "record_id": record["record_id"],
            "record_version": record["record_version"],
        }
    alternate = deepcopy(document["scenarios"][0])
    alternate["scenario_id"] = "alternate"
    alternate["name"] = "Alternate"
    document["scenarios"].append(alternate)
    data = json.dumps(document).encode()
    load_system_project(data)
    path = directory / "pinned-seed-project.json"
    path.write_bytes(data)
    return path


def test_cli_validate_analyze_and_compare_use_exact_file_backed_seed_pin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _pinned_project(tmp_path)

    assert main(["validate", str(path), "--compact"]) == 0
    report = load_validation_report(capsys.readouterr().out.encode())
    assert report.status is ValidationStatus.VALID

    status = main(["analyze", str(path), "--scenario", "ideal-intercepts", "--compact"])
    output = capsys.readouterr().out
    assert status == 0
    run = load_analysis_run(output.encode())
    assert isinstance(run, AnalysisRun)
    assert run.input.project_id == load_system_project(path.read_bytes()).project_id
    assert run.status.calculation_status.value == "complete"

    assert (
        main(["compare", str(path), "--baseline", "ideal-intercepts", "--compact"]) == 6
    )
    diff = load_scenario_diff(capsys.readouterr().out.encode())
    assert diff.status is DiffStatus.INCOMPLETE
    assert {item.scenario_id for item in diff.scenario_outcomes} == {
        "alternate",
        "ideal-intercepts",
    }
    assert all(item.outcome_type == "analysis_run" for item in diff.scenario_outcomes)


def test_desktop_analyze_matches_cli_for_pinned_seed(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = _pinned_project(tmp_path)
    assert (
        main(["analyze", str(path), "--scenario", "ideal-intercepts", "--compact"]) == 0
    )
    cli_run = load_analysis_run(capsys.readouterr().out.encode())
    assert isinstance(cli_run, AnalysisRun)
    window.project_actions.open_path(str(path))
    qtbot.waitUntil(lambda: window.session.source_path == str(path), timeout=10000)
    window.analysis.validate()
    qtbot.waitUntil(lambda: window.session.validation_current, timeout=10000)
    assert window.session.validation is not None
    assert window.session.validation.status is ValidationStatus.VALID
    window.scenario.setCurrentText("ideal-intercepts")
    window.analysis.analyze()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=30000)
    desktop_run = window.session.result
    assert isinstance(desktop_run, AnalysisRun)
    assert desktop_run.result_fingerprint == cli_run.result_fingerprint


def test_wrong_seed_pin_is_rejected_before_analysis(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _pinned_project(tmp_path)
    document = json.loads(path.read_text())
    document["catalog_manifests"][0]["content_hash"] = "sha256:" + "0" * 64
    path.write_text(json.dumps(document), encoding="utf-8")
    status = main(["analyze", str(path), "--scenario", "ideal-intercepts", "--compact"])
    report = json.loads(capsys.readouterr().out)
    assert status == 4
    assert report["status"] == "resource_error"
    assert any(
        item["code"] == "CAT_MANIFEST_MISMATCH" for item in report["diagnostics"]
    )
