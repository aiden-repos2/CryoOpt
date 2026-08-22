from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox
from pytestqt.qtbot import QtBot
from tests.gui.test_main_window import window as window

from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.project_storage import content_hash
from cryoopt.io.project_json import load_project_json, load_system_project


def _open_v1(window: MainWindow, source: Path, data: bytes) -> None:
    source.write_bytes(data)
    session = ProjectSession(load_project_json(data))
    session.mark_saved(data, str(source), content_hash(data))
    window.bind_session(session)


def test_conversion_saves_new_v2_project_and_preserves_source(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "original.json"
    destination = tmp_path / "converted.json"
    _open_v1(window, source, reference_bytes)
    assert window.commands["convert_v2"].isEnabled()
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *a, **k: (str(destination), "")
    )
    window.commands["convert_v2"].trigger()
    qtbot.waitUntil(
        lambda: window.session.source_path == str(destination), timeout=20000
    )
    assert source.read_bytes() == reference_bytes
    saved = load_system_project(destination.read_bytes())
    assert isinstance(saved, SystemProjectV2)
    assert saved.schema_version == 2
    assert saved.scenarios[0].study is None
    assert saved.migration_history[-1].migration_id == "project-v1-to-v2"
    assert window.session.draft["schema_version"] == 2
    assert not window.session.dirty
    assert not window.commands["convert_v2"].isEnabled()


def test_conversion_rejects_original_as_destination(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "original.json"
    _open_v1(window, source, reference_bytes)
    errors: list[str] = []
    monkeypatch.setattr(window, "show_error", lambda message: errors.append(message))
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *a, **k: (str(source), "")
    )
    window.commands["convert_v2"].trigger()
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0)
    assert len(errors) == 1 and "opened project" in errors[0]
    assert source.read_bytes() == reference_bytes
    assert window.session.source_path == str(source)


def test_cancelled_conversion_keeps_existing_destination(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "original.json"
    destination = tmp_path / "existing.json"
    destination.write_bytes(b"existing content")
    _open_v1(window, source, reference_bytes)
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *a, **k: (str(destination), "")
    )
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *a, **k: QMessageBox.StandardButton.Cancel,
    )
    window.project_actions.convert_to_v2()
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0)
    assert destination.read_bytes() == b"existing content"
    assert source.read_bytes() == reference_bytes
    assert window.session.source_path == str(source)
