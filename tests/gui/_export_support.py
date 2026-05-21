import json
from copy import deepcopy
from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox
from pytestqt.qtbot import QtBot
from tests.gui.test_workflow_boundaries import Desktop, wait_idle
from tests.unit._typed_fixture import variant_document

from cryoopt.application.compare_project import compare_project_execution_bytes
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.presented_result import present_result
from cryoopt.gui.project_session import ProjectSession
from cryoopt.io.project_json import load_project_json


def prepare_result(
    desktop: Desktop,
    qtbot: QtBot,
    reference_bytes: bytes,
    *,
    diff: bool = False,
) -> AnalysisRun | DiffExecution:
    window = desktop.window
    document = variant_document(reference_bytes, variants=False)
    if diff:
        other = deepcopy(document["scenarios"][0])
        other["scenario_id"] = "other"
        document["scenarios"].append(other)
    data = json.dumps(document).encode()
    window.bind_session(ProjectSession(load_project_json(data)))
    if diff:
        outcome = compare_project_execution_bytes(data, baseline_scenario_id="baseline")
        assert isinstance(outcome, DiffExecution)
        window.jobs.start(
            "compare", lambda _: present_result(outcome), window.analysis._analyzed
        )
    else:
        window.analysis.analyze()
    wait_idle(window, qtbot)
    result = window.session.result
    assert isinstance(result, (AnalysisRun, DiffExecution))
    assert window.session.result_current
    return result


def choose_file(
    monkeypatch: pytest.MonkeyPatch,
    destination: Path,
    *,
    confirm: bool = True,
    cancelled: bool = False,
) -> None:
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: ("" if cancelled else str(destination), ""),
    )
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: (
            QMessageBox.StandardButton.Yes
            if confirm
            else QMessageBox.StandardButton.Cancel
        ),
    )


def choose_bundle(
    monkeypatch: pytest.MonkeyPatch,
    destination: Path,
    *,
    figures: bool = False,
    accepted: bool = True,
) -> None:
    monkeypatch.setattr(
        QFileDialog, "getExistingDirectory", lambda *args, **kwargs: str(destination)
    )
    monkeypatch.setattr(
        QInputDialog,
        "getItem",
        lambda *args, **kwargs: (
            "CSV tables and PNG/SVG figures" if figures else "CSV tables",
            accepted,
        ),
    )


def forbid_reanalysis(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("exporting immutable results must not run analysis")

    monkeypatch.setattr(
        "cryoopt.application.analyze_project.evaluate_thermal_budget", forbidden
    )
