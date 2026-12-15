"""Build optimization reports from saved runs."""

import csv
import json
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import pytest
from tests.integration._optimization_support import (
    cable_document,
    generated_problem,
    project,
    ref,
)

import cryoopt.application.optimization_evaluation as optimization_evaluation
from cryoopt.application.optimization_export import (
    export_optimization_study,
    verify_optimization_export,
)
from cryoopt.application.optimization_workflow import (
    OptimizationStudy,
    run_optimization,
)
from cryoopt.contracts.optimization_problem import (
    CountOption,
    MetricTarget,
    OptimizationObjective,
)
from cryoopt.reporting.document import ReportPolicy
from cryoopt.reporting.optimization_report import compose_optimization_report
from cryoopt.reporting.pdf_backend import render_report_pdf
from cryoopt.version import RELEASE_NAME
from cryoopt.visualization.optimization_figure import render_pareto_figure
from cryoopt.visualization.optimization_views import optimization_views


def _study(*, pareto: bool = False) -> OptimizationStudy:
    source = project(cable_document())
    problem = generated_problem(
        source,
        counts=(
            CountOption(option_id="one", count=1),
            CountOption(option_id="two", count=2),
        ),
    )
    if pareto:
        problem = problem.model_copy(
            update={
                "objectives": (
                    *problem.objectives,
                    OptimizationObjective(
                        metric=MetricTarget(
                            metric_id="stage_margin_w",
                            case_id="nominal",
                            target_id="stage-50k",
                        ),
                        direction="max",
                    ),
                )
            }
        )
    return run_optimization(problem, {ref(source).project_fingerprint: source})


def test_compact_report_and_pdf_preserve_v1_report_contract() -> None:
    study = _study()
    report = compose_optimization_report(
        study.problem,
        study.result,
        study.runs,
        policy=ReportPolicy(include_figures=False),
    )
    assert report.report_schema_version == 2
    assert len(report.sections) == 4
    assert report.sections[2].tables[0].view_id == "optimization-selected"
    assert len(report.sections[2].tables[0].rows) == 1
    assert all(
        section.section_id in {"1", "2", "3", "4"} for section in report.sections
    )
    pdf = render_report_pdf(report, {})
    assert pdf.startswith(b"%PDF")
    reader = pytest.importorskip("pypdf").PdfReader(BytesIO(pdf))
    title = reader.pages[0].extract_text()
    assert RELEASE_NAME in title
    assert "Optimization report" in title


def test_pareto_report_figure_matches_saved_frontier() -> None:
    study = _study(pareto=True)
    report = compose_optimization_report(study.problem, study.result, study.runs)
    figure = report.sections[2].figures[0]
    assert figure.view.view_id == "optimization-pareto"
    assert (
        tuple(row.row_id for row in figure.view.rows)
        == study.result.pareto_candidate_ids
    )
    rendered = render_pareto_figure(figure.view, "png")
    assert render_report_pdf(report, {figure.figure_id: rendered.data}).startswith(
        b"%PDF"
    )


def test_missing_saved_run_is_rejected_before_reporting() -> None:
    study = _study()
    with pytest.raises(ValueError, match="saved run set"):
        compose_optimization_report(study.problem, study.result, ())


def test_runless_failures_are_visible_in_report_and_desktop_views(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    def fail_analysis(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("unavailable source")

    monkeypatch.setattr(optimization_evaluation, "analyze_project_bytes", fail_analysis)
    study = _study(pareto=True)
    assert study.result.completion_status == "complete_unverified"
    assert study.result.selected_candidate_id is None
    assert study.result.pareto_candidate_ids == ()
    assert all(
        candidate.outcome == "evaluation_failed"
        for candidate in study.result.candidates
    )
    report = compose_optimization_report(study.problem, study.result, study.runs)
    views = optimization_views(study.problem, study.result, {})
    assert "2 choices have no linked forward run" in " ".join(report.sections[0].notes)
    assert "2 choices have no linked forward run" in " ".join(views[1].notices)
    assert "Selection was withheld" in " ".join(report.sections[2].notes)
    assert "Selection withheld" in " ".join(views[1].notices)
    assert [(tag.name, tag.value, tag.source.path) for tag in views[1].statuses] == [
        ("completion_status", "complete_unverified", "/completion_status")
    ]
    assert "No eligible design" not in " ".join(report.sections[2].notes)
    assert report.sections[2].tables[0].rows == ()
    assert report.sections[2].figures == ()
    injected = replace(views[1], rows=views[0].rows[:1])
    guarded_figure = render_pareto_figure(injected, "svg").data.decode()
    assert "No Pareto front is asserted" in guarded_figure
    assert views[0].rows[0].row_id not in guarded_figure
    destination = tmp_path / "unverified-export"
    manifest = export_optimization_study(
        study, destination, figure_formats=("svg",), include_pdf=True
    )
    assert manifest.completion_status == "complete_unverified"
    figure = (destination / "optimization_pareto.svg").read_text()
    assert "Selection withheld: unverified choices" in figure
    assert "No feasible nondominated design" not in figure
    assert "Best among evaluated" not in figure
    pdf = (destination / "optimization_report.pdf").read_bytes()
    assert pdf.startswith(b"%PDF")
    assert b"/Subtype /Image" not in pdf


def test_export_publishes_compact_report_and_figure(tmp_path: Path) -> None:
    study = _study(pareto=True)
    destination = tmp_path / "optimization-export"
    manifest = export_optimization_study(
        study, destination, figure_formats=("svg",), include_pdf=True
    )
    assert manifest.artifact_type == "optimization_study"
    assert manifest.result_artifact_hash == study.result.checksum
    assert {item.filename for item in manifest.files} == {
        "optimization_candidates.csv",
        "optimization_case_runs.csv",
        "optimization_report.json",
        "optimization_report.pdf",
        "optimization_pareto.svg",
    }
    assert verify_optimization_export(destination) == manifest
    assert (destination / "optimization_report.pdf").read_bytes().startswith(b"%PDF")


def test_export_detects_modified_file_and_rejects_existing_output(
    tmp_path: Path,
) -> None:
    study = _study()
    destination = tmp_path / "optimization-export"
    export_optimization_study(study, destination)
    with pytest.raises(ValueError, match="destination must be empty"):
        export_optimization_study(study, destination)
    (destination / "optimization_candidates.csv").write_bytes(b"changed")
    with pytest.raises(ValueError, match="differs from manifest"):
        verify_optimization_export(destination)


def test_no_feasible_and_cancelled_reports_do_not_invent_a_solution(
    tmp_path: Path,
) -> None:
    source = project(cable_document())
    problem = generated_problem(source, counts=(CountOption(option_id="one", count=1),))
    inputs = {ref(source).project_fingerprint: source}
    infeasible = run_optimization(problem, inputs)
    assert infeasible.result.selected_candidate_id is None
    report = compose_optimization_report(problem, infeasible.result, infeasible.runs)
    assert report.sections[2].tables[0].rows == ()
    assert "No eligible design" in " ".join(report.sections[2].notes)
    exported = export_optimization_study(infeasible, tmp_path / "no-feasible")
    assert exported.completion_status == "complete"
    cancelled = run_optimization(problem, inputs, cancelled=lambda: True)
    assert cancelled.result.completion_status == "cancelled"
    cancelled_report = compose_optimization_report(
        problem, cancelled.result, cancelled.runs
    )
    assert cancelled_report.sections[2].tables[0].rows == ()
    report_notes = " ".join(
        note for section in cancelled_report.sections for note in section.notes
    )
    assert "cancelled" in report_notes.lower()
    cancelled_path = tmp_path / "cancelled"
    cancelled_manifest = export_optimization_study(cancelled, cancelled_path)
    assert cancelled_manifest.completion_status == "cancelled"
    with (cancelled_path / "optimization_candidates.csv").open(newline="") as handle:
        assert tuple(csv.DictReader(handle)) == ()


def test_manifest_loader_rejects_missing_required_type(tmp_path: Path) -> None:
    study = _study()
    destination = tmp_path / "optimization-export"
    export_optimization_study(study, destination)
    path = destination / "manifest.json"
    manifest = json.loads(path.read_text())
    del manifest["artifact_type"]
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="artifact_type"):
        verify_optimization_export(destination)
