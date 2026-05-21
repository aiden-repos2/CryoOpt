"""Worker-side bounded offline chart cache for a single desktop window."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from cryoopt.visualization.plotly_renderer import plotly_html
from cryoopt.visualization.view_types import ViewSpec

MAX_CHART_BYTES = 100 * 1024 * 1024


class PlotDocuments:
    def __init__(self) -> None:
        self._directory: TemporaryDirectory[str] | None = None

    def render(self, view: ViewSpec, *, metric_id: str | None = None) -> str:
        if self._directory is None:
            self._directory = TemporaryDirectory(prefix="cryoopt-charts-")
        data = plotly_html(view, metric_id=metric_id).encode("utf-8")
        if len(data) > MAX_CHART_BYTES:
            raise ValueError("Chart exceeds the desktop file limit; inspect the table.")
        directory = Path(self._directory.name)
        path = directory / (sha256(data).hexdigest() + ".html")
        # Keep the previous document until the next owned document is ready.
        path.write_bytes(data)
        others = [item for item in directory.glob("*.html") if item != path]
        for old in others[:-1]:
            old.unlink()
        return str(path)

    def close(self) -> None:
        if self._directory is not None:
            self._directory.cleanup()
            self._directory = None
