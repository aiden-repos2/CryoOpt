from pathlib import Path
from unittest.mock import patch

import pytest

from cryoopt import AnalysisRun, analyze_project_bytes
from cryoopt.gui.view_export import export_view
from cryoopt.visualization.run_views import run_views


def test_selected_view_exports_all_three_formats(
    tmp_path: Path, reference_bytes: bytes
) -> None:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    view = next(view for view in run_views(run) if view.kind == "stage_budget")
    for extension, marker in (
        ("png", b"\x89PNG"),
        ("svg", b"<?xml"),
        ("html", b"<!doctype html>"),
    ):
        path = tmp_path / f"view.{extension}"
        export_view(view, path, metric_id="capacity_w")
        assert path.read_bytes().startswith(marker)
        with pytest.raises(FileExistsError):
            export_view(view, path)


def test_failed_view_replacement_preserves_previous_file(
    tmp_path: Path, reference_bytes: bytes
) -> None:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    view = next(view for view in run_views(run) if view.kind == "stage_budget")
    path = tmp_path / "view.png"
    path.write_bytes(b"original")
    with (
        patch("cryoopt.gui.view_export.os.replace", side_effect=OSError("disk error")),
        pytest.raises(OSError, match="disk error"),
    ):
        export_view(view, path, overwrite=True)
    assert path.read_bytes() == b"original"
    assert tuple(tmp_path.iterdir()) == (path,)
