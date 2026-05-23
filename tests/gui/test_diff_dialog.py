import json
from copy import deepcopy

import pytest
from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot
from tests.gui.test_main_window import window as window
from tests.unit._typed_fixture import variant_document

from cryoopt.application.diff_execution import DiffExecution
from cryoopt.gui.analysis_actions import _DiffDialog
from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_session import ProjectSession
from cryoopt.io.project_json import load_project_json


def _bind_scenarios(window: MainWindow, data: bytes) -> None:
    document = variant_document(data, variants=False)
    other = deepcopy(document["scenarios"][0])
    other["scenario_id"] = "other"
    document["scenarios"].append(other)
    window.bind_session(
        ProjectSession(load_project_json(json.dumps(document).encode()))
    )


@pytest.mark.parametrize("change", ("session", "generation"))
def test_diff_dialog_refuses_changed_project(
    window: MainWindow,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
    change: str,
) -> None:
    _bind_scenarios(window, reference_bytes)

    def accept(dialog: _DiffDialog) -> int:
        if change == "session":
            window.bind_session(ProjectSession({"schema_version": 1}))
        else:
            draft = window.session.draft
            draft["extensions"] = {"note": "changed during scenario diff selection"}
            window._edited(draft)
            window.recovery.timer.stop()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(_DiffDialog, "exec", accept)
    window.analysis.compare()
    assert window.session.active_request is None
    assert window.jobs.runner.pending_count == 0
    assert window.session.result is None
    assert "project changed" in window.statusBar().currentMessage().lower()


def test_diff_dialog_keeps_explicit_baseline_and_selection(
    window: MainWindow,
    qtbot: QtBot,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _bind_scenarios(window, reference_bytes)

    def accept(dialog: _DiffDialog) -> int:
        dialog.scenarios.selectAll()
        dialog.baseline.setCurrentText("other")
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(_DiffDialog, "exec", accept)
    window.analysis.compare()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=20000)
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    result = window.session.result
    assert isinstance(result, DiffExecution)
    assert result.diff.baseline_scenario_id == "other"
    assert tuple(outcome.scenario_id for outcome in result.diff.scenario_outcomes) == (
        "baseline",
        "other",
    )


def test_cancelled_diff_does_not_dispatch(
    window: MainWindow,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _bind_scenarios(window, reference_bytes)
    monkeypatch.setattr(_DiffDialog, "exec", lambda _: QDialog.DialogCode.Rejected)
    window.analysis.compare()
    assert window.session.active_request is None
    assert window.jobs.runner.pending_count == 0
