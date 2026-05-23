from threading import Event

import pytest
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot
from tests.gui.test_main_window import window as window

from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_session import ProjectSession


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
