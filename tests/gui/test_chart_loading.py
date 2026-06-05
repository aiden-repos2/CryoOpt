"""Chart failures stay visible without changing the recorded analysis or table."""

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineLoadingInfo, QWebEnginePage
from pytestqt.qtbot import QtBot

from cryoopt.gui.plot_view import PlotView

FALLBACK = "Use the Table tab for exact values."
LoadStatus = QWebEngineLoadingInfo.LoadStatus


@pytest.fixture
def plot(qtbot: QtBot) -> Iterator[PlotView]:
    view = PlotView()
    view.resize(800, 600)
    with qtbot.waitExposed(view, timeout=10000):
        view.show()
    try:
        yield view
    finally:
        view.close()
        if not view._disposing:
            with qtbot.waitSignal(view.disposed, timeout=10000):
                view.shutdown()
        view.deleteLater()


def _event(url: QUrl, status: LoadStatus) -> QWebEngineLoadingInfo:
    return cast(
        QWebEngineLoadingInfo,
        SimpleNamespace(url=lambda: url, status=lambda: status, errorCode=lambda: -6),
    )


def _load(plot: PlotView, qtbot: QtBot, path: Path) -> None:
    path.write_text("<!doctype html><title>Owned chart probe</title><p>Chart</p>")
    with qtbot.waitSignal(plot.browser.loadFinished, timeout=20000) as loaded:
        plot.load_owned_document(str(path))
    assert loaded.args == [True]
    qtbot.waitUntil(lambda: plot.status.text().startswith("Chart document loaded."))


def test_initial_and_clear_reset_feedback(
    plot: PlotView, qtbot: QtBot, tmp_path: Path
) -> None:
    assert plot.status.text() == "No chart document loaded."
    assert not plot.retry.isEnabled()
    assert plot.retry.accessibleName() == "Retry loading the current chart"
    _load(plot, qtbot, tmp_path / "chart.html")
    assert FALLBACK in plot.status.text()
    assert not plot.retry.isEnabled()
    with qtbot.waitSignal(plot.browser.loadFinished, timeout=10000):
        plot.clear()
    assert plot.status.text() == "No chart document loaded."
    assert not plot.retry.isEnabled()
    assert plot.page.allowed == plot.requests.allowed == QUrl("about:blank")


def test_missing_owned_file_can_retry_exact_same_path(
    plot: PlotView, qtbot: QtBot, tmp_path: Path
) -> None:
    path = tmp_path / "missing.html"
    with qtbot.waitSignal(plot.browser.loadFinished, timeout=20000) as loaded:
        plot.load_owned_document(str(path))
    assert loaded.args == [False]
    qtbot.waitUntil(plot.retry.isEnabled)
    assert plot.status.text().startswith("Chart could not load (error ")
    assert FALLBACK in plot.status.text()
    url = QUrl.fromLocalFile(str(path))
    assert plot._current_url == plot.page.allowed == plot.requests.allowed == url
    path.write_text("<!doctype html><title>Recovered chart</title><p>Chart</p>")
    with qtbot.waitSignal(plot.browser.loadFinished, timeout=20000) as retried:
        plot.retry.setFocus()
        QTest.keyClick(plot.retry, Qt.Key.Key_Space)
    assert retried.args == [True]
    qtbot.waitUntil(lambda: plot.status.text().startswith("Chart document loaded."))
    assert plot.browser.url() == plot._current_url == url
    assert not plot.retry.isEnabled()


@pytest.mark.parametrize("fragment", ("", "source-table"))
def test_browser_reload_stop_and_retry_track_current_document(
    plot: PlotView, qtbot: QtBot, tmp_path: Path, fragment: str
) -> None:
    path = tmp_path / "chart.html"
    _load(plot, qtbot, path)
    current = QUrl.fromLocalFile(str(path))
    target = QUrl(current)
    if fragment:
        target.setFragment(fragment)
        plot.page.runJavaScript("location.hash = 'source-table'")
        qtbot.waitUntil(lambda: plot.browser.url() == target, timeout=10000)
    events: list[tuple[QUrl, LoadStatus, str, bool]] = []
    blocked: list[str] = []
    plot.requests.blocked.connect(blocked.append)

    def stop_reload(info: QWebEngineLoadingInfo) -> None:
        events.append(
            (info.url(), info.status(), plot.status.text(), plot.retry.isEnabled())
        )
        if info.status() == LoadStatus.LoadStartedStatus:
            plot.page.triggerAction(QWebEnginePage.WebAction.Stop)

    plot.page.loadingChanged.connect(stop_reload)
    try:
        with qtbot.waitSignal(plot.browser.loadFinished, timeout=20000) as stopped:
            plot.page.triggerAction(QWebEnginePage.WebAction.Reload)
        assert stopped.args == [False]
    finally:
        plot.page.loadingChanged.disconnect(stop_reload)
    assert events[0] == (
        target,
        LoadStatus.LoadStartedStatus,
        f"Loading chart document. {FALLBACK}",
        False,
    )
    assert events[-1][0] == target
    assert events[-1][1] in (LoadStatus.LoadStoppedStatus, LoadStatus.LoadFailedStatus)
    assert blocked == []
    assert plot.status.text().startswith("Chart could not load (error ")
    assert FALLBACK in plot.status.text()
    assert plot.retry.isEnabled()
    assert plot._current_url == plot.page.allowed == plot.requests.allowed == current
    with qtbot.waitSignal(plot.browser.loadFinished, timeout=20000) as retried:
        plot.retry.click()
    assert retried.args == [True]
    assert plot.browser.url() == current
    assert plot.status.text() == f"Chart document loaded. {FALLBACK}"
    assert not plot.retry.isEnabled()


def test_clear_discards_an_outstanding_load(
    plot: PlotView, qtbot: QtBot, tmp_path: Path
) -> None:
    _load(plot, qtbot, tmp_path / "chart.html")
    pending = QUrl.fromLocalFile(str(tmp_path / "not-created.html"))
    plot.load_owned_document(pending.toLocalFile())
    assert plot.status.text() == f"Loading chart document. {FALLBACK}"
    assert not plot.retry.isEnabled()
    plot.clear()
    for state in (
        LoadStatus.LoadStartedStatus,
        LoadStatus.LoadFailedStatus,
        LoadStatus.LoadSucceededStatus,
    ):
        plot._loading_changed(_event(pending, state))
    qtbot.waitUntil(lambda: plot.browser.url() == QUrl("about:blank"))
    assert plot.status.text() == "No chart document loaded."
    assert not plot.retry.isEnabled()


@pytest.mark.parametrize(
    "terminal", (LoadStatus.LoadSucceededStatus, LoadStatus.LoadFailedStatus)
)
def test_superseding_load_accepts_completion_without_another_start(
    plot: PlotView,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    terminal: LoadStatus,
) -> None:
    requested: list[QUrl] = []
    monkeypatch.setattr(plot.browser, "load", requested.append)
    previous = QUrl.fromLocalFile(str(tmp_path / "previous.html"))
    current = QUrl.fromLocalFile(str(tmp_path / "current.html"))
    plot.load_owned_document(previous.toLocalFile())
    plot._loading_changed(_event(previous, LoadStatus.LoadStartedStatus))
    plot.load_owned_document(current.toLocalFile())
    plot._loading_changed(_event(previous, LoadStatus.LoadStoppedStatus))
    assert plot.status.text() == f"Loading chart document. {FALLBACK}"
    assert not plot.retry.isEnabled()
    plot._loading_changed(_event(current, terminal))
    assert requested == [previous, current]
    assert plot._current_url == plot.page.allowed == plot.requests.allowed == current
    assert not plot._loading
    if terminal == LoadStatus.LoadSucceededStatus:
        assert plot.status.text() == f"Chart document loaded. {FALLBACK}"
        assert not plot.retry.isEnabled()
    else:
        assert plot.status.text() == f"Chart could not load (error -6). {FALLBACK}"
        assert plot.retry.isEnabled()


def test_stale_and_unowned_failures_preserve_current_feedback(
    plot: PlotView, qtbot: QtBot, tmp_path: Path
) -> None:
    previous = tmp_path / "previous.html"
    _load(plot, qtbot, previous)
    current = tmp_path / "current.html"
    _load(plot, qtbot, current)
    feedback = plot.status.text()
    for url in (QUrl.fromLocalFile(str(previous)), QUrl("https://example.invalid/")):
        for state in (
            LoadStatus.LoadStartedStatus,
            LoadStatus.LoadFailedStatus,
            LoadStatus.LoadStoppedStatus,
            LoadStatus.LoadSucceededStatus,
        ):
            plot._loading_changed(_event(url, state))
        assert plot.status.text() == feedback
        assert not plot.retry.isEnabled()
    outside = tmp_path / "outside.html"
    outside.write_text("<!doctype html><title>Unowned</title>")
    with qtbot.waitSignal(plot.browser.loadFinished, timeout=10000) as rejected:
        plot.browser.load(QUrl.fromLocalFile(str(outside)))
    assert rejected.args == [False]
    assert plot.status.text() == feedback
    assert not plot.retry.isEnabled()
    plot._loading_changed(
        _event(QUrl.fromLocalFile(str(current)), LoadStatus.LoadFailedStatus)
    )
    assert plot.status.text() == feedback


def test_renderer_termination_feedback_uses_current_document(
    plot: PlotView, qtbot: QtBot, tmp_path: Path
) -> None:
    status = QWebEnginePage.RenderProcessTerminationStatus.CrashedTerminationStatus
    plot._renderer_terminated(status, 9)
    assert plot.status.text() == "No chart document loaded."
    path = tmp_path / "chart.html"
    _load(plot, qtbot, path)
    plot._renderer_terminated(status, 9)
    assert plot.status.text() == f"Chart display stopped (exit code 9). {FALLBACK}"
    assert plot.retry.isEnabled()
    plot._loading_changed(
        _event(QUrl.fromLocalFile(str(path)), LoadStatus.LoadSucceededStatus)
    )
    assert plot.status.text() == f"Chart display stopped (exit code 9). {FALLBACK}"
    assert plot.retry.isEnabled()
    with qtbot.waitSignal(plot.browser.loadFinished, timeout=20000) as loaded:
        plot.retry.click()
    assert loaded.args == [True]
    assert plot.browser.url() == QUrl.fromLocalFile(str(path))
    assert not plot.retry.isEnabled()


def test_retry_requires_current_allow_lists(
    plot: PlotView, qtbot: QtBot, tmp_path: Path
) -> None:
    path = tmp_path / "chart.html"
    _load(plot, qtbot, path)
    plot._renderer_terminated(
        QWebEnginePage.RenderProcessTerminationStatus.CrashedTerminationStatus, 9
    )
    feedback = plot.status.text()
    plot.requests.allowed = QUrl("about:blank")
    plot.retry.click()
    assert plot.status.text() == feedback
    assert plot.browser.url() == QUrl.fromLocalFile(str(path))
    assert plot.retry.isEnabled()


def test_shutdown_ignores_late_callbacks_and_load_requests(
    plot: PlotView, qtbot: QtBot, tmp_path: Path
) -> None:
    path = tmp_path / "chart.html"
    _load(plot, qtbot, path)
    with qtbot.waitSignal(plot.disposed, timeout=10000):
        plot.shutdown()
    feedback = plot.status.text()
    plot._loading_changed(
        _event(QUrl.fromLocalFile(str(path)), LoadStatus.LoadFailedStatus)
    )
    plot._renderer_terminated(
        QWebEnginePage.RenderProcessTerminationStatus.CrashedTerminationStatus, 9
    )
    plot._retry()
    plot.clear()
    plot.load_owned_document(str(path))
    plot.shutdown()
    assert plot.status.text() == feedback
    assert not plot.retry.isEnabled()


@pytest.mark.parametrize(
    "path", ("relative.html", "https://example.invalid/chart.html")
)
def test_nonlocal_document_input_is_rejected(plot: PlotView, path: str) -> None:
    with pytest.raises(ValueError, match="absolute local file path"):
        plot.load_owned_document(path)
    assert plot.status.text() == "No chart document loaded."
