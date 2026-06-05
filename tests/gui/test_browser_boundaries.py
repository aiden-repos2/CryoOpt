"""Real offline WebEngine boundaries against harmless, locally owned probes."""

import json
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest
from pytestqt.qtbot import QtBot

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.plot_documents import PlotDocuments
from cryoopt.gui.plot_view import PlotView
from cryoopt.visualization.run_views import run_views


def _javascript(plot: PlotView, qtbot: QtBot, script: str) -> object:
    returned: list[object] = []
    plot.page.runJavaScript(script, returned.append)
    qtbot.waitUntil(lambda: bool(returned), timeout=10000)
    return returned[0]


def _graph_ready(plot: PlotView, qtbot: QtBot) -> bool:
    return (
        _javascript(
            plot,
            qtbot,
            "(() => { const graph = document.querySelector('.js-plotly-plot'); "
            "return Boolean(typeof Plotly === 'object' && graph && graph.data && "
            "graph.data.length && graph.querySelector('.main-svg') && "
            "document.querySelectorAll('#source-table tbody tr').length); })()",
        )
        is True
    )


@pytest.fixture
def owned_plot(qtbot: QtBot, reference_bytes: bytes) -> Iterator[tuple[PlotView, str]]:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    documents = PlotDocuments()
    view = next(view for view in run_views(run) if view.kind == "stage_budget")
    owned_path = documents.render(view)
    plot = PlotView()
    plot.resize(1000, 700)
    try:
        with qtbot.waitExposed(plot, timeout=10000):
            plot.show()
        with qtbot.waitSignal(plot.browser.loadFinished, timeout=20000) as loaded:
            plot.load_owned_document(owned_path)
        assert loaded.args == [True]
        qtbot.waitUntil(lambda: _graph_ready(plot, qtbot), timeout=20000)
        yield plot, owned_path
    finally:
        plot.close()
        with qtbot.waitSignal(plot.disposed, timeout=10000):
            plot.shutdown()
        plot.deleteLater()
        documents.close()


@pytest.fixture
def local_endpoint() -> Iterator[tuple[str, list[str]]]:
    requests: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            requests.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"local browser boundary probe")

        def log_message(self, format_string: str, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/blocked", requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()


def test_owned_chart_allows_its_source_table_fragment(
    owned_plot: tuple[PlotView, str], qtbot: QtBot
) -> None:
    plot, owned_path = owned_plot
    assert plot.browser.url() == QUrl.fromLocalFile(owned_path)
    _javascript(plot, qtbot, "location.hash = 'source-table'")
    qtbot.waitUntil(lambda: plot.browser.url().fragment() == "source-table")
    assert _graph_ready(plot, qtbot)
    with qtbot.waitSignal(plot.browser.loadFinished, timeout=20000) as reloaded:
        plot.browser.reload()
    assert reloaded.args == [True]
    assert plot.browser.url().fragment() == "source-table"
    qtbot.waitUntil(lambda: _graph_ready(plot, qtbot), timeout=20000)


@pytest.mark.parametrize("target_kind", ("network", "file"))
def test_unowned_navigation_is_rejected_without_loading_target(
    owned_plot: tuple[PlotView, str],
    local_endpoint: tuple[str, list[str]],
    qtbot: QtBot,
    tmp_path: Path,
    target_kind: str,
) -> None:
    plot, owned_path = owned_plot
    endpoint, requests = local_endpoint
    escaped = tmp_path / "outside.html"
    escaped.write_text("<title>UNOWNED FILE PROBE</title>", encoding="utf-8")
    target = (
        QUrl(endpoint) if target_kind == "network" else QUrl.fromLocalFile(str(escaped))
    )
    with qtbot.waitSignal(plot.browser.loadFinished, timeout=10000) as loaded:
        plot.browser.load(target)
    assert loaded.args == [False]
    assert plot.browser.url() == QUrl.fromLocalFile(owned_path)
    assert _graph_ready(plot, qtbot)
    assert requests == []


@pytest.mark.parametrize("target_kind", ("network", "file"))
def test_unowned_script_request_is_blocked_without_consuming_payload(
    owned_plot: tuple[PlotView, str],
    local_endpoint: tuple[str, list[str]],
    qtbot: QtBot,
    tmp_path: Path,
    target_kind: str,
) -> None:
    plot, _ = owned_plot
    endpoint, requests = local_endpoint
    escaped = tmp_path / "outside.js"
    escaped.write_text("window.unownedPayloadExecuted = true;", encoding="utf-8")
    target = (
        endpoint
        if target_kind == "network"
        else QUrl.fromLocalFile(str(escaped)).toString()
    )
    _javascript(
        plot,
        qtbot,
        "window.probeResult = 'pending'; "
        "const probe = document.createElement('script'); "
        "probe.onload = () => { window.probeResult = 'loaded'; }; "
        "probe.onerror = () => { window.probeResult = 'blocked'; }; "
        f"probe.src = {json.dumps(target)}; document.body.appendChild(probe);",
    )
    qtbot.waitUntil(
        lambda: _javascript(plot, qtbot, "window.probeResult") != "pending",
        timeout=10000,
    )
    assert _javascript(plot, qtbot, "window.probeResult") == "blocked"
    assert _javascript(plot, qtbot, "window.unownedPayloadExecuted === true") is False
    assert requests == []
    assert _graph_ready(plot, qtbot)


def test_network_download_is_cancelled_before_contacting_the_server(
    owned_plot: tuple[PlotView, str],
    local_endpoint: tuple[str, list[str]],
    qtbot: QtBot,
    tmp_path: Path,
) -> None:
    plot, _ = owned_plot
    endpoint, requests = local_endpoint
    plot.profile.setDownloadPath(str(tmp_path))
    states: list[QWebEngineDownloadRequest.DownloadState] = []
    plot.profile.downloadRequested.connect(
        lambda request: states.append(request.state())
    )
    plot.page.download(QUrl(endpoint), "blocked.txt")
    qtbot.waitUntil(lambda: bool(states), timeout=10000)
    assert states == [QWebEngineDownloadRequest.DownloadState.DownloadCancelled]
    assert requests == []
    assert list(tmp_path.iterdir()) == []
    assert _graph_ready(plot, qtbot)


def test_data_download_is_cancelled_before_any_file_is_written(
    owned_plot: tuple[PlotView, str], qtbot: QtBot, tmp_path: Path
) -> None:
    plot, _ = owned_plot
    plot.profile.setDownloadPath(str(tmp_path))
    states: list[QWebEngineDownloadRequest.DownloadState] = []
    plot.profile.downloadRequested.connect(
        lambda request: states.append(request.state())
    )
    plot.page.download(QUrl("data:text/plain,harmless-download-probe"), "blocked.txt")
    qtbot.waitUntil(lambda: bool(states), timeout=10000)
    assert states == [QWebEngineDownloadRequest.DownloadState.DownloadCancelled]
    assert list(tmp_path.iterdir()) == []
    assert _graph_ready(plot, qtbot)
