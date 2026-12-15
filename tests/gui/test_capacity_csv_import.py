from pathlib import Path
from typing import cast

import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox, QPushButton
from pytestqt.qtbot import QtBot
from tests.gui.test_main_window import window as window

from cryoopt.contracts.validation import ValidationStatus
from cryoopt.gui.editors.draft_values import Draft, value_at
from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_session import ProjectSession
from cryoopt.io.project_json import load_project_json

_STAGE = ("scenarios", 0, "system", "nodes", 1)
_RECORD = (*_STAGE, "capacity", "record")


def _open_import(window: MainWindow, project: bytes) -> QPushButton:
    window.bind_session(ProjectSession(load_project_json(project)))
    assert window.builder.focus_path("/scenarios/0/system/nodes/1")
    form = window.builder.form
    assert form is not None
    cast(QPushButton, form.fields[(*_STAGE, "capacity")]).click()
    form = window.builder.form
    assert form is not None
    cast(QPushButton, form.fields[_RECORD]).click()
    form = window.builder.form
    assert form is not None
    return next(
        item
        for item in form.findChildren(QPushButton)
        if item.accessibleName() == "Import cooling curve CSV"
    )


def test_import_capacity_csv_validates_and_is_one_edit(
    window: MainWindow,
    qtbot: QtBot,
    reference_bytes: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    action = _open_import(window, reference_bytes)
    previous = window.session.draft
    selected = tmp_path / "curve.csv"
    selected.write_text(
        "cooling_power_mW,temperature_mK\n4,3500\n6,4500\n", "utf-8-sig"
    )
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", lambda *args: (str(selected), "")
    )
    monkeypatch.setattr(
        QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes
    )
    action.click()
    updated = cast(Draft, value_at(window.session.draft, _RECORD))
    original = cast(Draft, value_at(previous, _RECORD))
    expected: Draft = {
        **original,
        "capacity_model": {
            "model_kind": "pchip_table",
            "knots": [
                {
                    "temperature": {"value": 3500, "unit": "mK"},
                    "capacity": {"value": 4, "unit": "mW"},
                },
                {
                    "temperature": {"value": 4500, "unit": "mK"},
                    "capacity": {"value": 6, "unit": "mW"},
                },
            ],
        },
    }
    assert updated == expected
    window.analysis.validate()
    qtbot.waitUntil(lambda: window.session.validation_current)
    assert window.session.validation is not None
    assert window.session.validation.status == ValidationStatus.VALID
    window.undo()
    assert window.session.draft == previous
    assert not window.session.can_undo


@pytest.mark.parametrize(
    "mode", ["cancel_picker", "cancel_replace", "invalid", "stale"]
)
def test_import_capacity_csv_leaves_draft_unchanged_on_cancel_or_error(
    mode: str,
    window: MainWindow,
    reference_bytes: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    action = _open_import(window, reference_bytes)
    previous = window.session.draft
    selected = tmp_path / "curve.csv"
    final_point = "3.5,6" if mode == "invalid" else "4.5,6"
    selected.write_text(f"temperature_K,capacity_mW\n3.5,4\n{final_point}\n")
    messages: list[str] = []

    def choose(*args: object) -> tuple[str, str]:
        if mode == "stale":
            window.builder.focus_path("/metadata")
        return ("" if mode == "cancel_picker" else str(selected)), ""

    def confirm(*args: object) -> QMessageBox.StandardButton:
        assert mode == "cancel_replace"
        return QMessageBox.StandardButton.Cancel

    monkeypatch.setattr(QFileDialog, "getOpenFileName", choose)
    monkeypatch.setattr(QMessageBox, "question", confirm)
    monkeypatch.setattr(
        QMessageBox, "warning", lambda parent, title, message: messages.append(message)
    )
    action.click()
    assert window.session.draft == previous
    assert not window.session.can_undo
    assert messages == (
        ["Line 3: temperatures must increase with each row."]
        if mode == "invalid"
        else []
    )
