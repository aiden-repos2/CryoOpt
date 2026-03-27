import hashlib
from datetime import UTC, datetime
from pathlib import Path

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.export_result import export_result_file
from cryoopt.application.run_context import RunContext
from cryoopt.contracts.run import AnalysisRun, RunEnvironment
from cryoopt.io.run_json import write_analysis_run


def test_real_svg_renderer_publishes_three_reconciled_figures(
    tmp_path: Path, reference_bytes: bytes
) -> None:
    outcome = analyze_project_bytes(
        reference_bytes,
        context=RunContext(
            run_id="run-export-svg",
            created_at_utc=datetime(2026, 8, 4, 12, tzinfo=UTC),
            environment=RunEnvironment(
                python_version="3.12.0",
                platform="test",
                dependencies=("pydantic==2.10", "scipy==1.15"),
            ),
        ),
    )
    assert isinstance(outcome, AnalysisRun)
    source = tmp_path / "run.json"
    destination = tmp_path / "bundle"
    write_analysis_run(source, outcome)

    manifest = export_result_file(source, destination, figure_formats=("svg",))
    figures = tuple(
        item for item in manifest.files if item.media_type == "image/svg+xml"
    )

    assert manifest.requested_figure_formats == ("svg",)
    assert tuple(item.filename for item in figures) == (
        "contributions.svg",
        "heat_budget.svg",
        "stage_margins.svg",
    )
    for item in figures:
        data = (destination / item.filename).read_bytes()
        assert b"<svg" in data[:1000]
        assert item.byte_size == len(data)
        assert item.sha256 == f"sha256:{hashlib.sha256(data).hexdigest()}"
