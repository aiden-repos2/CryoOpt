import json
from dataclasses import replace
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from cryoopt import AnalysisRun, analyze_project_bytes, analyze_project_file
from cryoopt.visualization.plotly_renderer import plotly_html
from cryoopt.visualization.plotly_traces import plot_traces
from cryoopt.visualization.run_views import run_views
from cryoopt.visualization.view_plot_data import available_metrics, row_cell
from cryoopt.visualization.view_renderer import render_view_png
from cryoopt.visualization.view_types import ViewSpec


class _PageAudit(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.remote_resources: list[str] = []
        self.cells: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag in {"script", "img", "iframe", "link"}:
            for name in ("src", "href"):
                value = attributes.get(name)
                if value is not None and not value.startswith("data:"):
                    self.remote_resources.append(value)
        cell_id = attributes.get("data-cell-id")
        if cell_id is not None:
            self.cells.append(cell_id)


def _views(data: bytes) -> tuple[ViewSpec, ...]:
    run = analyze_project_bytes(data)
    assert isinstance(run, AnalysisRun)
    return run_views(run)


def test_html_is_offline_deterministic_and_keeps_every_accessible_cell(
    reference_bytes: bytes,
) -> None:
    pytest.importorskip("plotly")
    for view in _views(reference_bytes):
        html = plotly_html(view)
        assert html == plotly_html(view)
        parser = _PageAudit()
        parser.feed(html)
        assert parser.remote_resources == []
        assert parser.cells == [cell.cell_id for row in view.rows for cell in row.cells]
        assert "tabindex='0'" in html or not view.rows
        assert "Skip chart to accessible source data" in html
        assert view.source_checksum in html


def test_html_escapes_project_text_in_charts_table_attributes_and_titles(
    reference_bytes: bytes,
) -> None:
    pytest.importorskip("plotly")
    view = _views(reference_bytes)[1]
    malicious = "</script><script>alert('untrusted')</script>"
    row = view.rows[0]
    cell = replace(
        row.cells[0],
        raw_value=malicious,
        display_value=malicious,
        display_text=malicious,
    )
    changed = replace(
        view, title=malicious, rows=(replace(row, cells=(cell, *row.cells[1:])),)
    )

    html = plotly_html(changed)

    assert malicious not in html
    assert "&lt;/script&gt;&lt;script&gt;" in html
    assert "alert('untrusted')" not in html
    parser = _PageAudit()
    parser.feed(html)
    assert parser.remote_resources == []


def test_plot_marks_reuse_source_values_and_cell_ids(reference_bytes: bytes) -> None:
    for view in _views(reference_bytes):
        traces = plot_traces(view, None)
        if view.kind == "heat_flow":
            expected = [
                row_cell(view, row, "heat_current_w").display_value for row in view.rows
            ]
            assert traces[0]["link"]["value"] == [value for value in expected if value]
        elif view.kind == "cooling_curve":
            plotted = [value for trace in traces for value in trace["y"]]
            expected = [
                row_cell(view, row, "capacity").display_value for row in view.rows
            ]
            assert plotted == expected
        else:
            by_id = {cell.cell_id: cell for row in view.rows for cell in row.cells}
            for trace in traces:
                for cell_id, value in zip(trace["ids"], trace["y"], strict=True):
                    assert by_id[cell_id].display_value == value


def test_null_and_zero_chart_values_are_kept_distinct(reference_bytes: bytes) -> None:
    document = json.loads(reference_bytes)
    node = document["scenarios"][0]["system"]["nodes"][1]
    node["capacity"]["record"]["capacity_model"]["capacity"]["value"] = 0.0
    views = _views(json.dumps(document).encode())
    budget = next(view for view in views if view.kind == "stage_budget")

    assert plot_traces(budget, "capacity_w")[0]["y"] == [0.0]
    assert plot_traces(budget, "reserve_fraction")[0]["y"] == [None]


def test_png_backend_is_deterministic_and_retains_source_metadata(
    reference_bytes: bytes,
) -> None:
    for view in _views(reference_bytes):
        png = render_view_png(view)
        assert png == render_view_png(view)
        assert png.startswith(b"\x89PNG\r\n\x1a\n")
        with Image.open(BytesIO(png)) as image:
            assert image.size == (1500, 900)
            metadata = json.loads(image.info["Description"])
        assert metadata["source_artifact_hash"] == view.source_checksum
        assert metadata["cells"] == [
            {
                "id": cell.cell_id,
                "path": cell.source.path,
                "artifact_hash": cell.source.checksum,
            }
            for row in view.rows
            for cell in row.cells
        ]


def test_unknown_metrics_fail_explicitly_in_both_backends(
    reference_bytes: bytes,
) -> None:
    for view in _views(reference_bytes):
        with pytest.raises(ValueError):
            plot_traces(view, "not-a-metric")
        with pytest.raises(ValueError):
            render_view_png(view, metric_id="not-a-metric")
    cooling = next(
        view for view in _views(reference_bytes) if view.kind == "cooling_curve"
    )
    assert available_metrics(cooling) == ("capacity",)


def test_cable_segment_node_categories_are_distinct_and_do_not_overlap() -> None:
    project = (
        Path(__file__).resolve().parents[3] / "examples/golden/gld_002/project.json"
    )
    run = analyze_project_file(project, scenario_id="ideal-intercepts")
    assert isinstance(run, AnalysisRun)
    view = next(item for item in run_views(run) if item.kind == "cable_contributions")
    trace = plot_traces(view, None)[0]

    assert len(set(trace["x"])) == len(view.rows)
    assert len(trace["y"]) == len(view.rows)
    for row, label in zip(view.rows, trace["x"], strict=True):
        assert row_cell(view, row, "contribution").display_text in label
        assert row_cell(view, row, "node_id").display_text in label
