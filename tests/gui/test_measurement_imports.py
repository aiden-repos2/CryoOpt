"""Tests for desktop confirmation, baseline classification and installed examples."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtWidgets import QDialog, QFileDialog
from pytestqt.qtbot import QtBot
from tests.gui.test_main_window import window as window
from tests.gui.test_workflow_boundaries import wait_idle

from cryoopt.application.measurement_samples import save_measurement_samples
from cryoopt.application.reference_projects import reference_project_bytes
from cryoopt.application.sweep_draft import Draft
from cryoopt.contracts.capacity import AccountingClass
from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.measurement_dialogs import EditPreview, FitDialog
from cryoopt.gui.project_session import ProjectSession


def test_desktop_measurement_workflows(tmp_path: Path) -> None:
    folder = tmp_path / "measurements"
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.desktop.measurement_check",
            "--output",
            str(folder),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=115,
        check=False,
        env={
            **os.environ,
            "PYTHONPATH": os.pathsep.join((str(root / "src"), str(root))),
            "QT_QPA_PLATFORM": "offscreen",
            "QTWEBENGINE_CHROMIUM_FLAGS": "--disable-gpu",
        },
    )
    log = folder / "measurement-check.json"
    assert log.exists(), result.stderr
    report = json.loads(log.read_text())
    assert result.returncode == 0 and report["passed"], report.get("failure")
    assert "8%, target 25%" in report["diff"]["warning"]
    for label in ("measurement-first", "model-first"):
        assert (folder / report[label]["run"]).is_file()
        assert "14 mK" in report[label]["estimate"]


@pytest.mark.parametrize("decision", ["accept", "cancel", "stale"])
def test_heat_baseline_dialog_is_one_guarded_edit(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    decision: str,
) -> None:
    draft = json.loads(reference_project_bytes("wiring"))
    stage = draft["scenarios"][0]["system"]["nodes"][-1]
    stage["capacity"]["record"]["capacity_basis"] = "incremental_external_load"
    window.bind_session(ProjectSession(draft))
    sample = save_measurement_samples(tmp_path) / "heat_loads.csv"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(sample), ""))
    seen = []

    def choose(dialog: EditPreview) -> QDialog.DialogCode:
        seen.append(dialog.preview.scenario_id)
        assert not dialog.ok.isEnabled()
        assert "sample-lines" in dialog.preview.summary
        for item, widget in dialog.choices.items():
            assert item.stage_id == "mxc"
            widget.setCurrentIndex(1 if item.owner_id == "sample-lines" else 2)
        assert dialog.ok.isEnabled()
        if decision == "stale":
            window.undo()
            window._edited({"schema_version": 2})
        if decision == "cancel":
            return QDialog.DialogCode.Rejected
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(EditPreview, "exec", choose)
    window.commands["loads"].trigger()
    wait_idle(window, qtbot)
    assert seen == ["baseline"]
    if decision == "stale":
        assert window.session.draft == {"schema_version": 2}
        return
    if decision == "accept":
        current: Draft = window.session.draft
        updated = current["scenarios"][0]["system"]["nodes"][-1]
        assigned = updated["capacity"]["contribution_accounting"]
        assert assigned["sample-lines"] == AccountingClass.INCLUDED_IN_SOURCE_BASELINE
        assert assigned["sample-fixed"] == AccountingClass.INCREMENTAL_EXTERNAL
        window.undo()
    assert window.session.draft == draft
    assert not window.session.can_undo


def test_plate_prediction_requires_two_loads_and_matching_conditions(
    window: MainWindow,
    tmp_path: Path,
) -> None:
    from cryoopt.application.heater_sweep import (
        accept_fit,
        inspect_sweep,
        preview_sweep,
    )

    stage = preview_sweep(save_measurement_samples(tmp_path) / "heater_plate.csv")
    copy = accept_fit(stage.draft, stage.scenario_id, "plate_bilinear")
    fit = inspect_sweep(copy, copy["scenarios"][-1]["scenario_id"])
    form = FitDialog(window, fit)
    assert not form.ok.isEnabled()
    form.power.setText("5")
    form.conditions.setChecked(True)
    assert not form.ok.isEnabled()
    form.q4.setText("0.5")
    assert form.ok.isEnabled()
    form.conditions.setChecked(False)
    assert not form.ok.isEnabled()
