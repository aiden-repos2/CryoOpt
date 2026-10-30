from pathlib import Path
from threading import Event

import pytest
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot
from tests.gui.test_main_window import window as window

from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.recovery_store import RecoveryRecord


@pytest.mark.parametrize("dialog", ("dirty", "background"))
@pytest.mark.parametrize("change", ("session", "generation"))
def test_close_dialog_cannot_discard_a_changed_project(
    window: MainWindow,
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    dialog: str,
    change: str,
) -> None:
    started, release = Event(), Event()
    monkeypatch.setattr(window, "confirm_abandon", window.lifecycle.confirm_abandon)
    if dialog == "dirty":
        window.session.mark_recovered(None, None)
    else:

        def work() -> None:
            started.set()
            assert release.wait(5)

        window.jobs.start("analyze", lambda _: work(), lambda *_: None)
        qtbot.waitUntil(started.is_set)

    def answer(*args: object, **kwargs: object) -> QMessageBox.StandardButton:
        if change == "session":
            window.bind_session(ProjectSession({"schema_version": 1, "new": True}))
        else:
            draft = window.session.draft
            draft["new"] = True
            window._edited(draft)
        window.recovery.timer.stop()
        return (
            QMessageBox.StandardButton.Discard
            if dialog == "dirty"
            else QMessageBox.StandardButton.Yes
        )

    monkeypatch.setattr(QMessageBox, "question", answer)
    try:
        event = QCloseEvent()
        window.lifecycle.close_event(event)
        assert not event.isAccepted()
        assert not window.lifecycle.closing
        assert window.isVisible() and window.isEnabled()
        assert window.session.draft["new"] is True
        assert "project changed" in window.statusBar().currentMessage().lower()
        assert not window.recovery.store.entries()
    finally:
        release.set()
        qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=10000)
        monkeypatch.setattr(window, "confirm_abandon", lambda: True)


def test_unchanged_dirty_close_saves_recovery_then_shuts_down(
    window: MainWindow, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    window.session.mark_recovered(None, None)
    monkeypatch.setattr(window, "confirm_abandon", window.lifecycle.confirm_abandon)
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: (
            QMessageBox.StandardButton.Discard
            if args[1] == "Unsaved draft"
            else QMessageBox.StandardButton.Yes
        ),
    )
    window.close()
    qtbot.waitUntil(lambda: not window.isVisible(), timeout=10000)
    assert window.lifecycle.safe_to_close
    assert len(window.recovery.store.entries()) == 1


def test_unchanged_close_waits_for_a_started_file_write(
    window: MainWindow, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, release = Event(), Event()
    delivered: list[object] = []

    def write() -> int:
        started.set()
        assert release.wait(5)
        return 42

    # This starts after the first close decision, as a nested-loop completion can.
    def confirm() -> bool:
        window.jobs.start(
            "save",
            lambda _: write(),
            lambda _, value: delivered.append(value),
            mutating=True,
        )
        qtbot.waitUntil(started.is_set)
        return True

    monkeypatch.setattr(window, "confirm_abandon", confirm)
    monkeypatch.setattr(
        QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes
    )
    window.close()
    assert window.lifecycle.closing and window.isVisible()
    assert window.write_locked and window.session.active_request is not None
    release.set()
    qtbot.waitUntil(lambda: not window.isVisible(), timeout=10000)
    assert delivered == [42]
    assert window.lifecycle.safe_to_close


@pytest.mark.parametrize(
    "choice",
    (QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.Cancel),
    ids=("close", "cancel"),
)
def test_recovery_write_finishes_during_background_close_question(
    window: MainWindow,
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    choice: QMessageBox.StandardButton,
) -> None:
    started, release = Event(), Event()
    window.session.mark_recovered(None, None)
    monkeypatch.setattr(window, "confirm_abandon", window.lifecycle.confirm_abandon)
    save = window.recovery.store.save

    def delayed_save(record: RecoveryRecord) -> Path:
        started.set()
        assert release.wait(5)
        return save(record)

    monkeypatch.setattr(window.recovery.store, "save", delayed_save)
    dialogs: list[str] = []

    def answer(*args: object, **kwargs: object) -> QMessageBox.StandardButton:
        dialogs.append(str(args[1]))
        if args[1] == "Unsaved draft":
            return QMessageBox.StandardButton.Discard
        assert args[1] == "Background work"
        qtbot.waitUntil(started.is_set)
        assert window.jobs.runner.pending_count == 1
        assert not window.lifecycle.closing
        release.set()
        qtbot.waitUntil(lambda: window.jobs.settled)
        assert not window.lifecycle.closing
        return choice

    monkeypatch.setattr(QMessageBox, "question", answer)
    try:
        window.close()
        assert dialogs == ["Unsaved draft", "Background work"]
        assert window.jobs.runner.pending_count == 0
        assert len(window.recovery.store.entries()) == 1
        if choice == QMessageBox.StandardButton.Yes:
            qtbot.waitUntil(lambda: not window.isVisible(), timeout=2000)
            assert window.lifecycle.safe_to_close
        else:
            assert window.isVisible() and window.isEnabled()
            assert not window.lifecycle.closing
    finally:
        release.set()
        qtbot.waitUntil(lambda: window.jobs.settled, timeout=10000)
        if window.isVisible():
            window.lifecycle.abort_close()
        monkeypatch.setattr(window, "confirm_abandon", lambda: True)


def test_background_write_failure_aborts_waiting_close(
    window: MainWindow, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, release = Event(), Event()
    errors: list[str] = []

    def write() -> None:
        started.set()
        assert release.wait(5)
        raise OSError("Recovery write failed")

    monkeypatch.setattr(
        window, "show_error", lambda message, details=None: errors.append(message)
    )
    monkeypatch.setattr(
        QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes
    )
    window.jobs.background(lambda _: write(), lambda *_: None)
    qtbot.waitUntil(started.is_set)
    try:
        window.close()
        assert window.lifecycle.closing and not window.isEnabled()
        release.set()
        qtbot.waitUntil(lambda: window.jobs.settled)
        assert window.isVisible() and window.isEnabled()
        assert not window.lifecycle.closing and not window.lifecycle.safe_to_close
        assert errors == ["Recovery write failed"]
    finally:
        release.set()
        qtbot.waitUntil(lambda: window.jobs.settled, timeout=10000)
