"""Exercise the actual method bodies with fake Qt edges and no Qt imports."""

import ast
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock
from urllib.parse import urlsplit

from cryoopt.visualization.plotly_traces import plot_traces

ROOT = Path(__file__).resolve().parents[2]


def methods(
    relative: str,
    name: str,
    selected: set[str],
    namespace: dict[str, Any],
    source: str | None = None,
) -> type[Any]:
    tree = ast.parse(source if source is not None else (ROOT / relative).read_text())
    cls = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == name
    )
    cls.bases = []
    cls.body = [
        node
        for node in cls.body
        if isinstance(node, ast.FunctionDef) and node.name in selected
    ]
    module = ast.Module(
        body=[
            ast.ImportFrom(
                module="__future__", names=[ast.alias(name="annotations")], level=0
            ),
            cls,
        ],
        type_ignores=[],
    )
    exec(compile(ast.fix_missing_locations(module), relative, "exec"), namespace)
    return cast(type[Any], namespace[name])


@dataclass(frozen=True)
class Url:
    value: str = ""

    @classmethod
    def fromLocalFile(cls, path: str) -> "Url":
        return cls(Path(path).absolute().as_uri())

    def toString(self) -> str:
        return self.value

    def isEmpty(self) -> bool:
        return not self.value

    def isLocalFile(self) -> bool:
        return urlsplit(self.value).scheme == "file"

    def host(self) -> str:
        return urlsplit(self.value).netloc


class LoadStatus:
    LoadStartedStatus = "started"
    LoadSucceededStatus = "succeeded"
    LoadFailedStatus = "failed"
    LoadStoppedStatus = "stopped"


def event(url: Url, status: str) -> SimpleNamespace:
    return SimpleNamespace(url=lambda: url, status=lambda: status, errorCode=lambda: -6)


def plot_view() -> Any:
    cls = methods(
        "src/cryoopt/gui/plot_view.py",
        "PlotView",
        {
            "loaded_document",
            "_invalidate_document",
            "load_owned_document",
            "_load_current",
            "_loading_changed",
            "_show_failure",
            "_retry",
            "clear",
            "shutdown",
            "_renderer_terminated",
        },
        {
            "QUrl": Url,
            "QDir": SimpleNamespace(
                isAbsolutePath=lambda value: Path(value).is_absolute()
            ),
            "QWebEngineLoadingInfo": SimpleNamespace(LoadStatus=LoadStatus),
        },
    )
    plot = cls()
    plot._disposing = False
    plot._current_url = Url()
    plot._loading = False
    plot._load_generation = 0
    plot._loaded_document = None
    plot.status = SimpleNamespace(setText=Mock())
    plot.retry = Mock()
    plot.retry.isEnabled.return_value = False
    plot.retry.setEnabled.side_effect = lambda value: setattr(
        plot.retry.isEnabled, "return_value", value
    )
    plot.browser = Mock()
    plot._clear_timer = Mock()
    plot.page = Mock(allowed=Url())
    plot.page.url.side_effect = lambda: plot._current_url
    plot.page.requestedUrl.side_effect = lambda: plot._current_url
    plot.requests = SimpleNamespace(allowed=Url())
    plot.profile = Mock()
    plot.disposed = Mock()
    return plot


class Run:
    pass


@dataclass
class SmokeHarness:
    workflow: Any
    plot: SimpleNamespace
    callbacks: list[Callable[[object], None]]
    scripts: list[str]
    save: Mock
    start: Mock


def smoke_workflow(source: str | None = None) -> SmokeHarness:
    cls = methods(
        "tools/desktop/smoke_workflow.py",
        "SmokeWorkflow",
        {
            "_select_chart",
            "_probe_chart",
            "_start_outputs",
        },
        {"AnalysisRun": Run, "create_outputs": Mock(), "plot_traces": plot_traces},
        source,
    )
    workflow = cls()
    workflow.phase = "chart"
    workflow.chart_ready = False
    workflow._chart_document = None
    workflow.probe_pending = False
    workflow.output = Path("/disposable/output")
    workflow.report = {}
    workflow._outputs_ready = Mock()
    callbacks: list[Callable[[object], None]] = []
    scripts: list[str] = []

    def javascript(script: str, callback: Callable[[object], None]) -> None:
        scripts.append(script)
        callbacks.append(callback)

    plot = SimpleNamespace(
        loaded_document=None,
        isVisible=lambda: True,
        page=SimpleNamespace(runJavaScript=javascript),
    )
    save, start = Mock(return_value=True), Mock()
    workflow.window = SimpleNamespace(
        results=SimpleNamespace(
            plot=plot,
            views=(),
            selector=SimpleNamespace(setCurrentIndex=Mock()),
            tabs=SimpleNamespace(setCurrentWidget=Mock()),
        ),
        session=SimpleNamespace(result=Run()),
        grab=lambda: SimpleNamespace(save=save),
        jobs=SimpleNamespace(start=start),
    )
    return SmokeHarness(workflow, plot, callbacks, scripts, save, start)
