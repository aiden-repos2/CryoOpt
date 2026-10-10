import json
import platform
from itertools import pairwise
from math import ceil
from pathlib import Path
from threading import Event
from time import perf_counter

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit
from pytestqt.qtbot import QtBot
from tests.gui.test_workflow_boundaries import Desktop, wait_idle
from tests.gui.test_workflow_boundaries import desktop as desktop

from cryoopt.application.reference_projects import reference_project_bytes
from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_session import ProjectSession
from cryoopt.io.project_json import load_project_json

ROOT = Path(__file__).parents[2]
PATH = "/scenarios/0/system/nodes/1/temperature/value"


def _report(name: str, samples: list[float], limit: float) -> None:
    ordered = sorted(samples)
    p95 = ordered[ceil(len(ordered) * 0.95) - 1]
    print(
        json.dumps(
            {
                "measurement": name,
                "sample_count": len(samples),
                "seconds": samples,
                "p95_seconds": p95,
                "target_seconds": limit,
                "target_met": p95 <= limit,
                "python": platform.python_version(),
                "platform": platform.platform(),
                "machine": platform.machine(),
                "qt_platform": QApplication.platformName(),
                "scope": "warm source-mode reference check; not user evaluation",
            },
            sort_keys=True,
        )
    )
    assert p95 <= limit


def test_warm_source_shell_becomes_keyboard_interactive(
    qtbot: QtBot, tmp_path: Path, qapp: QApplication
) -> None:
    samples: list[float] = []
    for index in range(21):
        before = perf_counter()
        window = MainWindow(tmp_path / str(index))
        try:
            with qtbot.waitExposed(window, timeout=10000):
                window.show()
            window.raise_()
            window.activateWindow()
            qtbot.waitUntil(window.isActiveWindow, timeout=10000)
            QApplication.processEvents()
            location = window.builder.location
            location.setFocus()
            qtbot.waitUntil(
                lambda target=location: QApplication.focusWidget() is target,
                timeout=10000,
            )
            QTest.keyClick(location, Qt.Key.Key_Tab)
            assert QApplication.focusWidget() is not location
            if index:
                samples.append(perf_counter() - before)
        finally:

            def closed(current: MainWindow = window) -> bool:
                return not current.isVisible()

            window.recovery.timer.stop()
            wait_idle(window, qtbot)
            window.close()
            qtbot.waitUntil(closed, timeout=10000)
            window.result_actions.documents.close()
            window.deleteLater()
            QApplication.processEvents()
    _report("shell:imports-and-Qt-already-warm", samples, 3.0)


@pytest.mark.parametrize("fixture", ("first-slice", "10-stage-200-paths"))
def test_warm_reference_open_and_validate_responsiveness(
    desktop: Desktop,
    qtbot: QtBot,
    tmp_path: Path,
    fixture: str,
) -> None:
    window = desktop.window
    data = (
        reference_project_bytes()
        if fixture == "first-slice"
        else (
            ROOT / "examples/performance/reference_10_stage_200_paths/project.json"
        ).read_bytes()
    )
    source = tmp_path / "project.json"
    source.write_bytes(data)
    samples: list[float] = []
    for index in range(21):
        before = perf_counter()
        window.project_actions.open_path(str(source))
        wait_idle(window, qtbot)
        window.analysis.validate()
        wait_idle(window, qtbot)
        assert window.session.validation_current
        if index:
            samples.append(perf_counter() - before)
    _report(f"open-validate:{fixture}", samples, 1.0)


def test_edit_diagnostic_focus_and_tree_selection_responsiveness(
    desktop: Desktop,
    qtbot: QtBot,
) -> None:
    window = desktop.window
    data = (
        ROOT / "examples/performance/reference_10_stage_200_paths/project.json"
    ).read_bytes()
    window.bind_session(ProjectSession(load_project_json(data)))
    assert window.builder.focus_path(PATH)
    edits: list[float] = []
    focus: list[float] = []
    selections: list[float] = []
    for index in range(21):
        before = perf_counter()
        assert window.builder.focus_path(PATH)
        QApplication.processEvents()
        focus_time = perf_counter() - before
        field = window.builder.findChild(QLineEdit, "field:" + PATH)
        assert field is not None
        field.selectAll()
        before = perf_counter()
        QTest.keyClicks(field, "4" if index % 2 else "5")
        QApplication.processEvents()
        edit_time = perf_counter() - before
        window.recovery.timer.stop()
        before = perf_counter()
        item = window.builder.navigation.topLevelItem(index % 2)
        assert item is not None
        window.builder.navigation.setCurrentItem(item)
        QApplication.processEvents()
        if index:
            focus.append(focus_time)
            edits.append(edit_time)
            selections.append(perf_counter() - before)
    _report("edit:10-stage-200-paths", edits, 0.1)
    _report("diagnostic-focus:10-stage-200-paths", focus, 0.1)
    _report("tree-selection:10-stage-200-paths", selections, 0.1)


def test_long_work_keeps_event_loop_live_and_cancel_acknowledges_immediately(
    desktop: Desktop,
    qtbot: QtBot,
) -> None:
    window = desktop.window
    started, release = Event(), Event()
    delivered: list[object] = []
    ticks: list[float] = []
    timer = QTimer(window)
    timer.setInterval(10)
    timer.timeout.connect(lambda: ticks.append(perf_counter()))

    def operation() -> int:
        started.set()
        assert release.wait(5)
        return 42

    timer.start()
    window.jobs.start(
        "analyze",
        lambda _: operation(),
        lambda request, result: delivered.append(result),
    )
    qtbot.waitUntil(started.is_set)
    try:
        qtbot.wait(550)
        assert window.progress.isVisible()
        assert window.session.active_request is not None
        before = perf_counter()
        window.commands["cancel"].trigger()
        elapsed = perf_counter() - before
        assert window.session.active_request is None
        assert "discarded" in window.statusBar().currentMessage().lower()
        assert window.jobs.runner.pending_count == 1
        _report("cancel-acknowledgement", [elapsed], 0.25)
    finally:
        release.set()
        wait_idle(window, qtbot)
        timer.stop()
    assert not delivered and len(ticks) >= 20
    gaps = [right - left for left, right in pairwise(ticks)]
    _report("event-loop-gap-during-worker", gaps, 0.1)
