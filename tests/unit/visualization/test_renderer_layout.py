from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import matplotlib as mpl
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.legend import Legend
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


@pytest.mark.parametrize(
    ("project", "scenario_id"),
    [
        (ROOT / "examples/first_slice/project.json", "baseline"),
        (PROJECT, "reference-200-paths"),
    ],
)
def test_legends_stay_between_status_and_data_without_covering_either(
    project: Path, scenario_id: str,
) -> None:
    outcome = analyze_project_file(project, scenario_id=scenario_id)
    assert isinstance(outcome, AnalysisRun)

    for spec in run_figure_specs(outcome):
        with mpl.rc_context(cast(Any, renderer._RC_PARAMS)):
            figure = renderer._build_figure(spec)
        canvas = FigureCanvasAgg(figure)
        canvas.draw()  # type: ignore[no-untyped-call]
        backend_renderer = canvas.get_renderer()  # type: ignore[no-untyped-call]
        (legend,) = cast(list[Legend], figure.findobj(Legend))
        legend_box = legend.get_window_extent(backend_renderer)
        texts = cast(list[Text], figure.findobj(Text))
        status = _with_prefix(texts, "Scenario ")
        footer = _with_prefix(texts, "Project ")

        assert _contains(figure.bbox, legend_box)
        assert figure.axes[0].bbox.y1 < legend_box.y0
        assert legend_box.y1 < status.get_window_extent(backend_renderer).y0
        assert footer.get_window_extent(backend_renderer).y1 < legend_box.y0
        assert tuple(item.get_text() for item in legend.get_texts()) == tuple(
            series.label for series in spec.series
        )
        figure.clear()


def test_missing_data_panels_keep_the_message_without_a_legend() -> None:
    outcome = analyze_project_file(ROOT / "examples/first_slice/project.json")
    assert isinstance(outcome, AnalysisRun)

    for spec in run_figure_specs(outcome):
        missing = replace(
            spec,
            series=tuple(
                replace(series, values=(None,) * len(series.values))
                for series in spec.series
            ),
        )
        figure = renderer._build_figure(missing)
        canvas = FigureCanvasAgg(figure)
        canvas.draw()  # type: ignore[no-untyped-call]
        assert not figure.findobj(Legend)
        assert not figure.axes[0].patches
        texts = cast(list[Text], figure.findobj(Text))
        message = next(item for item in texts if item.get_text() == spec.empty_message)
        assert _contains(figure.bbox, message.get_window_extent())
        figure.clear()


def _with_prefix(texts: list[Text], prefix: str) -> Text:
    return next(item for item in texts if item.get_text().startswith(prefix))


def _contains(outer: BboxBase, inner: BboxBase) -> bool:
    return bool(
        outer.x0 <= inner.x0
        and outer.y0 <= inner.y0
        and outer.x1 >= inner.x1
        and outer.y1 >= inner.y1
    )
