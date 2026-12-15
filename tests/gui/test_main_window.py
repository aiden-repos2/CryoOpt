from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QAction
from PySide6.QtWebEngineCore import QWebEngineLoadingInfo
from PySide6.QtWidgets import QLabel, QMessageBox, QWidget
from pytestqt.qtbot import QtBot
from tests.gui.browser_events import BrowserEvents

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.project_storage import content_hash
from cryoopt.io.project_json import load_project_json
from cryoopt.version import RELEASE_NAME


@pytest.fixture
def window(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[MainWindow]:
    instance = MainWindow(tmp_path / "recovery")
    errors: list[str] = []
    monkeypatch.setattr(
        instance, "show_error", lambda message, details=None: errors.append(message)
    )
    monkeypatch.setattr(instance, "confirm_abandon", lambda: True)
    with qtbot.waitExposed(instance, timeout=10000):
        instance.show()
    yield instance
    instance.recovery.timer.stop()
    qtbot.waitUntil(lambda: instance.jobs.runner.pending_count == 0, timeout=20000)
    instance.close()
    qtbot.waitUntil(lambda: not instance.isVisible(), timeout=10000)
    instance.result_actions.documents.close()
    instance.deleteLater()
    assert not errors


def test_release_is_visible_on_launch_and_in_about(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    header = window.findChild(QLabel, "release-name")
    assert header is not None and header.isVisible()
    assert header.text() == RELEASE_NAME
    assert not window.windowIcon().pixmap(32, 32).isNull()
    assert window.scenario.placeholderText() == "No scenarios yet"
    assert window.state_label.text() == "New project"
    assert window.windowTitle() == f"{RELEASE_NAME} · Untitled"
    dialogs = []

    def record(parent: QWidget, title: str, text: str) -> None:
        assert parent is window and title == "About CryoOpt"
        dialogs.append(text)

    monkeypatch.setattr(QMessageBox, "about", record)
    about = window.commands["about"]
    assert about.menuRole() == QAction.MenuRole.AboutRole
    about.trigger()
    assert len(dialogs) == 1 and RELEASE_NAME in dialogs[0]


def _wait_for_plotly(window: MainWindow, qtbot: QtBot) -> tuple[bool, ...]:
    samples: list[bool] = []
    pending = False

    def received(value: object) -> None:
        nonlocal pending
        pending = False
        samples.append(value is True)

    def ready() -> bool:
        nonlocal pending
        if samples and samples[-1]:
            return True
        if not pending:
            pending = True
            window.results.plot.page.runJavaScript(
                "(() => { const graph = document.querySelector('.js-plotly-plot'); "
                "return Boolean(typeof Plotly === 'object' && graph && "
                "graph.data && graph.data.length > 0 && "
                "graph.querySelector('.main-svg') && "
                "document.querySelectorAll('#source-table tbody tr').length > 0); "
                "})()",
                received,
            )
        return False

    qtbot.waitUntil(ready, timeout=20000)
    assert samples[-1] is True
    return tuple(samples)


def test_open_validate_and_analyze_matches_public_api(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
) -> None:
    path = tmp_path / "project.json"
    path.write_bytes(reference_bytes)
    events = BrowserEvents(window.results.plot)
    window.project_actions.open_path(str(path))
    qtbot.waitUntil(lambda: window.session.source_path == str(path), timeout=10000)
    assert window.windowTitle() == f"{RELEASE_NAME} · {path}"
    assert window.state_label.text() == "Saved"
    assert not window.session.dirty
    window.analysis.validate()
    qtbot.waitUntil(lambda: window.session.validation_current, timeout=10000)
    window.analysis.analyze()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=20000)
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    outcome = window.session.result
    reference = analyze_project_bytes(reference_bytes)
    assert isinstance(outcome, AnalysisRun) and isinstance(reference, AnalysisRun)
    assert outcome.result_fingerprint == reference.result_fingerprint
    assert outcome.input.input_fingerprint == reference.input.input_fingerprint
    selected = window.results.selected_view
    assert selected is not None
    assert window.results.table.source_model.rowCount() == len(selected.rows)
    assert window.commands["report"].isEnabled()
    assert window.results.tabs.currentWidget() is window.results.table
    assert not window.results.plot.isVisible()
    window.results.selector.setCurrentIndex(
        next(
            i
            for i, view in enumerate(window.results.views)
            if view.kind == "stage_budget"
        )
    )
    window.results.tabs.setCurrentWidget(window.results.plot)
    with events.diagnose():
        assert window.results.plot.isVisible()
        qtbot.waitUntil(
            lambda: any(url.startswith("file:") and ok for url, ok in events.loads),
            timeout=20000,
        )
        _wait_for_plotly(window, qtbot)


def test_chart_readiness_waits_for_actual_delayed_plotly_initialization(
    window: MainWindow, qtbot: QtBot, reference_bytes: bytes
) -> None:
    events = BrowserEvents(window.results.plot)
    window.bind_session(ProjectSession(load_project_json(reference_bytes)))
    window.commands["analyze"].trigger()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=20000)
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    assert window.results.tabs.currentWidget() is window.results.table
    assert not window.results.plot.isVisible()
    window.results.selector.setCurrentIndex(
        next(
            i
            for i, view in enumerate(window.results.views)
            if view.kind == "stage_budget"
        )
    )
    window.results.tabs.setCurrentWidget(window.results.plot)
    with events.diagnose():
        assert window.results.plot.isVisible()
        _wait_for_plotly(window, qtbot)
    page = window.results.plot.page
    purged: list[object] = []
    # Remove the real graph, then initialize the same data on a later event turn.
    page.runJavaScript(
        "(() => { const graph = document.querySelector('.js-plotly-plot'); "
        "window.deferredChart = {graph, data: graph.data, layout: graph.layout}; "
        "Plotly.purge(graph); return true; })()",
        purged.append,
    )
    qtbot.waitUntil(lambda: bool(purged), timeout=10000)
    assert purged == [True]
    QTimer.singleShot(
        150,
        lambda: page.runJavaScript(
            "Plotly.newPlot(window.deferredChart.graph, "
            "window.deferredChart.data, window.deferredChart.layout)"
        ),
    )
    with events.diagnose():
        samples = _wait_for_plotly(window, qtbot)
        assert samples[0] is False
        assert samples[-1] is True


def test_browser_failure_history_is_bounded_and_in_pytest_output(
    window: MainWindow,
) -> None:
    events = BrowserEvents(window.results.plot)
    for index in range(100):
        events.record("blocked", f"https://example.test/probe-{index}.html", "x" * 1000)
    with pytest.raises(AssertionError) as failure, events.diagnose():
        raise AssertionError("Chart readiness failed")
    rendered = str(failure.getrepr())
    assert "Chart readiness failed" in rendered
    assert "Browser event history:" in rendered
    assert "https://example.test/probe-99.html" in rendered
    assert "https://example.test/probe-0.html" not in rendered
    assert "failure_snapshot" in rendered
    assert len(events.events) == 32
    assert len(rendered) < 30000


def test_chart_load_failure_preserves_result_and_exact_table(
    window: MainWindow, qtbot: QtBot, tmp_path: Path, reference_bytes: bytes
) -> None:
    events = BrowserEvents(window.results.plot)
    window.bind_session(ProjectSession(load_project_json(reference_bytes)))
    window.analysis.analyze()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=20000)
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    result = window.session.result
    view = window.results.selected_view
    assert isinstance(result, AnalysisRun) and view is not None
    plot = window.results.plot
    window.results.tabs.setCurrentWidget(plot)
    missing = QUrl.fromLocalFile(str(tmp_path / "missing-chart.html"))
    with events.diagnose():
        qtbot.waitUntil(lambda: plot.loaded_document is not None, timeout=20000)
        with qtbot.waitSignal(
            plot.page.loadingChanged,
            timeout=20000,
            check_params_cb=lambda info: (
                info.url() == missing
                and info.status() == QWebEngineLoadingInfo.LoadStatus.LoadFailedStatus
            ),
        ):
            plot.load_owned_document(missing.toLocalFile())
        qtbot.waitUntil(plot.retry.isEnabled)
    assert "Use the Table tab for exact values." in plot.status.text()
    window.results.tabs.setCurrentWidget(window.results.table)
    assert window.results.table.isVisible()
    assert window.session.result is result and window.session.result_current
    assert window.jobs.runner.pending_count == 0
    assert window.commands["report"].isEnabled()
    model = window.results.table.source_model
    assert model.view is view
    assert model.rowCount() == len(view.rows)
    assert model.columnCount() == len(view.columns)
    for row_index, row in enumerate(view.rows):
        for column_index, cell in enumerate(row.cells):
            assert model.data(model.index(row_index, column_index)) == cell.display_text


def test_edit_marks_result_stale_and_disables_current_report(
    window: MainWindow,
    qtbot: QtBot,
    reference_bytes: bytes,
) -> None:
    window.bind_session(ProjectSession(load_project_json(reference_bytes)))
    window.analysis.analyze()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=20000)
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    draft = window.session.draft
    draft["extensions"] = {"note": "edited"}
    window.builder.draft_changed.emit(draft)
    assert not window.session.result_current
    assert "STALE" in window.results.status.text()
    assert not window.commands["report"].isEnabled()
    window.undo()
    assert not window.session.result_current
    assert not window.session.dirty


def test_saved_project_uses_atomic_worker_path(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
) -> None:
    path = tmp_path / "project.json"
    path.write_bytes(reference_bytes)
    session = ProjectSession(load_project_json(reference_bytes))
    session.mark_saved(reference_bytes, str(path), content_hash(reference_bytes))
    window.bind_session(session)
    window.project_actions.save()
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    assert not window.session.dirty
    assert window.session.source_hash == content_hash(path.read_bytes())
