import json
from pathlib import Path

from cryoopt import (
    ScenarioDiff,
    compare_project_bytes,
    compare_project_file,
)
from cryoopt.visualization.diff_views import diff_views
from cryoopt.visualization.view_cells import pointer_value, view_source
from cryoopt.visualization.view_plot_data import row_cell

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "examples/golden/gld_010/project.json"
PAIR = ("total-a-reference", "total-b-payload-plus")


def _check(diff: ScenarioDiff) -> None:
    source = view_source(diff)
    saved = diff.model_dump_json()
    views = diff_views(diff)
    assert views == diff_views(diff)
    assert saved == diff.model_dump_json()
    for view in views:
        for row in view.rows:
            for cell in row.cells:
                assert pointer_value(source.payload, cell.source.path) == cell.raw_value
                for tag in cell.statuses:
                    assert pointer_value(source.payload, tag.source.path) == tag.value


def test_diff_views_preserve_exact_deltas_and_statuses() -> None:
    outcome = compare_project_file(
        PROJECT, baseline_scenario_id=PAIR[0], scenario_ids=PAIR
    )
    assert isinstance(outcome, ScenarioDiff)
    _check(outcome)
    views = diff_views(outcome)
    metrics = tuple(view for view in views if view.kind == "scenario_comparison")
    assert views[0].view_id == "summary-diff"
    assert len(metrics) == len(outcome.metrics)
    for metric, view in zip(outcome.metrics, metrics, strict=True):
        for source_cell, row in zip(metric.cells, view.rows, strict=True):
            assert (
                row_cell(view, row, "source_value").raw_value
                == source_cell.source_value
            )
            assert (
                row_cell(view, row, "absolute_delta").raw_value
                == source_cell.absolute_delta
            )
            assert (
                row_cell(view, row, "relative_delta").raw_value
                == source_cell.relative_delta
            )


def test_incompatible_diff_keeps_every_scenario_when_metrics_are_absent() -> None:
    outcome = compare_project_file(PROJECT, baseline_scenario_id=PAIR[0])
    assert isinstance(outcome, ScenarioDiff)
    assert not outcome.metrics
    views = diff_views(outcome)
    _check(outcome)
    assert len(views) == 2
    assert len(views[0].rows) == 4
    assert views[0].statuses[0].value == "failed"


def test_resource_failed_scenario_remains_in_tables_without_fake_zero_deltas() -> None:
    document = json.loads(PROJECT.read_bytes())
    document["scenarios"] = document["scenarios"][:2]
    document["catalog_manifests"] = [
        {
            "catalog_id": "missing",
            "catalog_version": "1.0.0",
            "content_hash": "sha256:" + "a" * 64,
            "source_kind": "user_snapshot",
            "resource_path": "missing.json",
            "expected_evidence_status": "unreviewed",
            "expected_licensing_status": "user_supplied",
        }
    ]
    document["scenarios"][1]["system"]["nodes"][1]["capacity"]["record"] = {
        "source_kind": "catalog",
        "catalog_id": "missing",
        "record_id": "capacity",
        "record_version": "1.0.0",
    }
    outcome = compare_project_bytes(
        json.dumps(document).encode(), baseline_scenario_id=PAIR[0]
    )
    assert isinstance(outcome, ScenarioDiff)
    _check(outcome)
    views = diff_views(outcome)
    overview = next(view for view in views if view.view_id == "diff-outcomes")
    metrics = tuple(view for view in views if view.kind == "scenario_comparison")
    assert overview.rows[1].cells[3].display_value == "resource_error"
    for view in metrics:
        assert row_cell(view, view.rows[1], "source_value").display_value is None
        assert row_cell(view, view.rows[1], "absolute_delta").display_value is None
