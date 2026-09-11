"""A file-backed exact pin exposes the optional seed to both user entry points."""

import json
from importlib.resources import files
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from tests.conftest import ROOT
from tests.gui.test_main_window import window as window

from cryoopt.cli.app import main
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.main_window import MainWindow
from cryoopt.io.project_json import load_system_project
from cryoopt.io.run_json import load_analysis_run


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
    data = json.dumps(document).encode()
    load_system_project(data)
    path = directory / "pinned-seed-project.json"
    path.write_bytes(data)
    return path


def test_cli_analyze_uses_only_exact_file_backed_seed_pin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _pinned_project(tmp_path)
    status = main(["analyze", str(path), "--scenario", "ideal-intercepts", "--compact"])
    output = capsys.readouterr().out
    assert status == 0
    run = load_analysis_run(output.encode())
    assert isinstance(run, AnalysisRun)
    assert run.input.project_id == load_system_project(path.read_bytes()).project_id
    assert run.status.calculation_status.value == "complete"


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
