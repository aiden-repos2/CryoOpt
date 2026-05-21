from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from tests.gui._export_support import (
    choose_bundle,
    choose_file,
    forbid_reanalysis,
    prepare_result,
)
from tests.gui.test_workflow_boundaries import Desktop, wait_idle
from tests.gui.test_workflow_boundaries import desktop as desktop

from cryoopt.application.export_manifest import verify_export_bundle
from cryoopt.application.export_result import export_result_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.diff_json import (
    load_scenario_diff,
    scenario_diff_json,
)
from cryoopt.io.run_json import analysis_run_json, load_analysis_run
from cryoopt.visualization.plotly_renderer import plotly_html
from cryoopt.visualization.view_renderer import render_view_png, render_view_svg


@pytest.mark.parametrize("diff", (False, True))
def test_current_result_json_exports_the_exact_sealed_document(
    desktop: Desktop,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
    diff: bool,
) -> None:
    result = prepare_result(desktop, qtbot, reference_bytes, diff=diff)
    window = desktop.window
    destination = tmp_path / "result.json"
    destination.write_bytes(b"explicitly replaced")
    choose_file(monkeypatch, destination)
    forbid_reanalysis(monkeypatch)
    assert window.commands["json"].isEnabled()
    window.commands["json"].trigger()
    wait_idle(window, qtbot)
    data = destination.read_bytes()
    if isinstance(result, AnalysisRun):
        assert data == analysis_run_json(result)
        assert load_analysis_run(data) == result
    else:
        assert data == scenario_diff_json(result.diff)
        assert load_scenario_diff(data) == result.diff
    assert window.session.result is result and window.session.result_current
    assert not window.write_locked
    assert "Export complete" in window.statusBar().currentMessage()


@pytest.mark.parametrize(
    ("diff", "figures"), ((False, False), (False, True), (True, False))
)
def test_gui_bundle_matches_byte_service_and_verifies_every_hash(
    desktop: Desktop,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
    diff: bool,
    figures: bool,
) -> None:
    result = prepare_result(desktop, qtbot, reference_bytes, diff=diff)
    data = (
        analysis_run_json(result)
        if isinstance(result, AnalysisRun)
        else scenario_diff_json(result.diff)
    )
    formats = ("png", "svg") if figures else ()
    reference = tmp_path / "reference"
    expected = export_result_bytes(data, reference, figure_formats=formats)
    destination = tmp_path / "bundle"
    destination.mkdir()
    choose_bundle(monkeypatch, destination, figures=figures)
    forbid_reanalysis(monkeypatch)
    desktop.window.commands["bundle"].trigger()
    wait_idle(desktop.window, qtbot)
    assert verify_export_bundle(destination) == expected
    assert {item.name for item in destination.iterdir()} == {
        item.name for item in reference.iterdir()
    }
    for path in reference.iterdir():
        assert (destination / path.name).read_bytes() == path.read_bytes()


@pytest.mark.parametrize("diff", (False, True))
@pytest.mark.parametrize("extension", ("png", "svg", "html"))
def test_selected_chart_keeps_requested_metric_and_exact_renderer_output(
    desktop: Desktop,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
    diff: bool,
    extension: str,
) -> None:
    prepare_result(desktop, qtbot, reference_bytes, diff=diff)
    window = desktop.window
    for index in range(window.results.selector.count()):
        window.results.selector.setCurrentIndex(index)
        view = window.results.selected_view
        if view is not None and view.kind == (
            "scenario_comparison" if diff else "stage_budget"
        ):
            break
    view = window.results.selected_view
    assert view is not None
    window.results.metrics.setCurrentIndex(1)
    metric = window.results.metrics.currentData()
    assert isinstance(metric, str)
    wait_idle(window, qtbot)
    expected = (
        plotly_html(view, metric_id=metric).encode()
        if extension == "html"
        else (render_view_png if extension == "png" else render_view_svg)(
            view, metric_id=metric
        )
    )
    destination = tmp_path / f"selected.{extension}"
    choose_file(monkeypatch, destination)
    forbid_reanalysis(monkeypatch)
    window.commands["chart"].trigger()
    wait_idle(window, qtbot)
    assert destination.read_bytes() == expected
    assert window.results.selected_view is view
    assert window.results.metrics.currentData() == metric
