from pathlib import Path
from typing import cast

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.text import Text
from matplotlib.transforms import BboxBase

from cryoopt.application.analyze_project import analyze_project_file
from cryoopt.contracts.run import AnalysisRun
from cryoopt.visualization import matplotlib_renderer as renderer
from cryoopt.visualization import run_figure_specs

ROOT = Path(__file__).parents[3]
PROJECT = ROOT / "examples/performance/reference_10_stage_200_paths/project.json"


def test_supported_size_figure_context_stays_in_reserved_bands() -> None:
    outcome = analyze_project_file(PROJECT, scenario_id="reference-200-paths")
    assert isinstance(outcome, AnalysisRun)

    for spec in run_figure_specs(outcome):
        figure = renderer._build_figure(spec)
        canvas = FigureCanvasAgg(figure)
        canvas.draw()  # type: ignore[no-untyped-call]
        backend_renderer = canvas.get_renderer()  # type: ignore[no-untyped-call]
        texts = cast(list[Text], figure.findobj(Text))
        status = _with_prefix(texts, "Scenario ")
        footer = _with_prefix(texts, "Project ")
        x_label = figure.axes[0].xaxis.label

        assert "\n" in status.get_text()
        for artist in (status, footer, x_label):
            assert _contains(figure.bbox, artist.get_window_extent(backend_renderer))
        assert footer.get_window_extent(backend_renderer).y1 < (
            x_label.get_window_extent(backend_renderer).y0
        )

        if spec.selection_note is not None:
            note = _with_prefix(texts, "Showing ")
            note_box = note.get_window_extent(backend_renderer)
            assert footer.get_window_extent(backend_renderer).y1 < note_box.y0
            assert note_box.y1 < x_label.get_window_extent(backend_renderer).y0


def _with_prefix(texts: list[Text], prefix: str) -> Text:
    return next(item for item in texts if item.get_text().startswith(prefix))


def _contains(outer: BboxBase, inner: BboxBase) -> bool:
    return bool(
        outer.x0 <= inner.x0
        and outer.y0 <= inner.y0
        and outer.x1 >= inner.x1
        and outer.y1 >= inner.y1
    )
