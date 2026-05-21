from threading import Event

import pytest
from pytestqt.qtbot import QtBot
from tests.gui.test_main_window import window as window

from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.session_requests import SessionRequest


def test_view_changes_do_not_cancel_foreground_work(
    window: MainWindow, qtbot: QtBot
) -> None:
    started, release = Event(), Event()
    delivered: list[object] = []

    def delayed(request: SessionRequest) -> str:
        started.set()
        assert release.wait(10)
        return "application"

    window.jobs.start("analyze", delayed, lambda _, value: delivered.append(value))
    qtbot.waitUntil(started.is_set)
    request = window.session.active_request
    try:
        window.jobs.render("chart", lambda _: "old", lambda _, x: delivered.append(x))
        window.jobs.render("chart", lambda _: "new", lambda _, x: delivered.append(x))
        assert window.session.active_request is request
    finally:
        release.set()
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0)
    assert delivered == ["application", "new"]


def test_late_render_is_rejected_after_edit(window: MainWindow, qtbot: QtBot) -> None:
    started, release = Event(), Event()
    delivered: list[object] = []

    def delayed(request: SessionRequest) -> str:
        started.set()
        assert release.wait(10)
        return "stale"

    window.jobs.render("chart", delayed, lambda _, value: delivered.append(value))
    qtbot.waitUntil(started.is_set)
    try:
        window._edited({"schema_version": 1, "invalid_number": "not a number"})
        window.recovery.timer.stop()
    finally:
        release.set()
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0)
    assert delivered == []


def test_delivery_defect_is_contained_and_next_work_can_run(
    window: MainWindow, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    errors: list[tuple[str, str | None]] = []
    monkeypatch.setattr(
        window,
        "show_error",
        lambda message, details=None: errors.append((message, details)),
    )

    def fail(request: SessionRequest, outcome: object) -> None:
        raise RuntimeError("display defect")

    window.jobs.start("validate", lambda _: "returned", fail)
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0)
    assert len(errors) == 1
    assert "could not be displayed" in errors[0][0]
    assert "display defect" in (errors[0][1] or "")
    assert window.session.active_request is None
    delivered: list[object] = []
    window.jobs.start("validate", lambda _: "next", lambda _, x: delivered.append(x))
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0)
    assert delivered == ["next"]
