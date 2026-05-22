from dataclasses import replace

import pytest

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.reporting import ReportPolicy, compose_report
from cryoopt.visualization.plotly_renderer import plotly_html
from cryoopt.visualization.run_views import run_views
from cryoopt.visualization.temperature_display import temperature_display
from cryoopt.visualization.view_renderer import render_view_svg


def test_temperature_units_preserve_sources_and_render_matching_axes(
    reference_bytes: bytes,
) -> None:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    original = next(view for view in run_views(run) if view.kind == "cooling_curve")
    converted = temperature_display(original, "mK")
    for old_row, new_row in zip(original.rows, converted.rows, strict=True):
        for before, after in zip(old_row.cells, new_row.cells, strict=True):
            assert after.source == before.source
            assert after.raw_value == before.raw_value
            assert after.unit == before.unit
            assert after.statuses == before.statuses
            if before.display_unit == "K":
                assert isinstance(before.display_value, (int, float))
                assert after.display_value == pytest.approx(before.display_value * 1000)
            else:
                assert after is before
    assert converted.source_checksum == run.checksum
    assert converted.source_result_fingerprint == run.result_fingerprint
    assert temperature_display(converted, "K") == original
    assert temperature_display(converted, "mK") == converted
    assert "Temperature (mK)" in plotly_html(converted)
    assert b"Temperature (mK)" in render_view_svg(converted)


def test_unavailable_temperature_stays_unavailable(reference_bytes: bytes) -> None:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    view = next(view for view in run_views(run) if view.kind == "cooling_curve")
    row = view.rows[0]
    cell = replace(
        row.cells[1], raw_value=None, display_value=None, display_text="Unavailable"
    )
    view = replace(
        view, rows=(replace(row, cells=(row.cells[0], cell, *row.cells[2:])),)
    )
    changed = temperature_display(view, "mK").rows[0].cells[1]
    assert changed.raw_value is None and changed.display_value is None
    assert changed.display_text == "Unavailable"
    with pytest.raises(ValueError, match="K or mK"):
        temperature_display(view, "W")


def test_report_policy_pins_temperature_unit_without_changing_run(
    reference_bytes: bytes,
) -> None:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    original = run.model_dump_json()
    kelvin = compose_report(run)
    millikelvin = compose_report(run, policy=ReportPolicy(temperature_unit="mK"))
    assert kelvin.semantic_hash != millikelvin.semantic_hash
    assert kelvin.sources == millikelvin.sources
    assert kelvin.audit == millikelvin.audit
    for section in millikelvin.sections:
        for figure in section.figures:
            assert all(
                cell.display_unit != "K"
                for row in figure.view.rows
                for cell in row.cells
            )
    assert run.model_dump_json() == original
    with pytest.raises(ValueError, match="K or mK"):
        ReportPolicy(temperature_unit="W")
