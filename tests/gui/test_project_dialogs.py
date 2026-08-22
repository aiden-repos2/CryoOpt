from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox
from pytestqt.qtbot import QtBot
from tests.gui.test_main_window import window as window

from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.project_storage import content_hash
from cryoopt.io.project_json import load_project_json


@pytest.mark.parametrize(
    "command", ("open", "save_as", "save_draft", "convert_to_v2")
)
@pytest.mark.parametrize("change", ("session", "generation"))
def test_project_dialog_refuses_changed_draft(
    window: MainWindow,
    qtbot: QtBot,
    reference_bytes: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    change: str,
) -> None:
    window.bind_session(ProjectSession(load_project_json(reference_bytes)))
    selected = tmp_path / ("new.cryodraft" if command == "save_draft" else "new.json")
    if command == "open":
        selected.write_bytes(reference_bytes)

    def choose(*args: object, **kwargs: object) -> tuple[str, str]:
        if change == "session":
            window.bind_session(ProjectSession({"schema_version": 1}))
        else:
            draft = window.session.draft
            draft["extensions"] = {"note": "changed while dialog was open"}
            window._edited(draft)
            window.recovery.timer.stop()
        return str(selected), ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", choose)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes
    )
    getattr(window.project_actions, command)()
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0)
    assert "project changed" in window.statusBar().currentMessage().lower()
    assert window.session.source_path is None
    if command == "open":
        assert selected.read_bytes() == reference_bytes
    else:
        assert not selected.exists()


def test_new_refuses_changed_session_during_discard_dialog(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    replacement = ProjectSession({"schema_version": 1, "preserve": "this draft"})

    def confirm() -> bool:
        window.bind_session(replacement)
        return True

    monkeypatch.setattr(window, "confirm_abandon", confirm)
    window.project_actions.new()
    assert window.session is replacement
    assert "project changed" in window.statusBar().currentMessage().lower()


def test_save_confirmation_refuses_superseded_inspection(
    window: MainWindow,
    qtbot: QtBot,
    reference_bytes: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    destination = tmp_path / "existing.json"
    destination.write_bytes(reference_bytes)
    window.bind_session(ProjectSession(load_project_json(reference_bytes)))
    request = window.session.request("open")

    def confirm(*args: object, **kwargs: object) -> QMessageBox.StandardButton:
        window.bind_session(ProjectSession({"schema_version": 1}))
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", confirm)
    window.project_actions._save_destination(
        request, (str(destination), content_hash(reference_bytes))
    )
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0)
    assert destination.read_bytes() == reference_bytes
    assert window.session.source_path is None


def test_local_draft_export_cannot_replace_opened_source(
    window: MainWindow,
    qtbot: QtBot,
    reference_bytes: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "project.cryodraft"
    source.write_bytes(reference_bytes)
    window.bind_session(ProjectSession(load_project_json(reference_bytes)))
    window.session.mark_saved(
        reference_bytes, str(source), content_hash(reference_bytes)
    )
    errors: list[str] = []
    monkeypatch.setattr(
        window, "show_error", lambda message, details=None: errors.append(message)
    )
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *a, **k: (str(source), "")
    )
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes
    )
    window.project_actions.save_draft()
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0)
    assert len(errors) == 1 and "opened project" in errors[0]
    assert source.read_bytes() == reference_bytes
