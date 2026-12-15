"""CLI export projects a saved study through the shared verified service."""

import builtins
import json
from argparse import Namespace
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from tests.integration._optimization_support import (
    cable_document,
    generated_problem,
    project,
    ref,
)

from cryoopt.application.optimization_bundle import save_optimization_study
from cryoopt.application.optimization_export import verify_optimization_export
from cryoopt.application.optimization_workflow import run_optimization
from cryoopt.cli.app import main
from cryoopt.cli.export_optimization import run_export_optimization
from cryoopt.contracts.optimization_problem import (
    CountOption,
    MetricTarget,
    OptimizationObjective,
)


def _saved_study(path: Path, *, pareto: bool = False) -> None:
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
    study = run_optimization(problem, {ref(source).project_fingerprint: source})
    save_optimization_study(path, study)


def _args(
    study: Path, output: Path, *, figures: str = "none", pdf: bool = False
) -> Namespace:
    return Namespace(study=str(study), output=str(output), figures=figures, pdf=pdf)


def test_saved_pareto_study_exports_pdf_and_svg(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    study = tmp_path / "study"
    output = tmp_path / "export"
    _saved_study(study, pareto=True)
    assert run_export_optimization(_args(study, output, figures="svg", pdf=True)) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["artifact_type"] == "optimization_study"
    assert {item["filename"] for item in summary["files"]} >= {
        "optimization_report.pdf",
        "optimization_pareto.svg",
        "optimization_candidates.csv",
    }
    assert (
        verify_optimization_export(output).result_artifact_hash
        == summary["result_artifact_hash"]
    )


def test_missing_study_has_document_error_envelope(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    status = run_export_optimization(_args(tmp_path / "missing", tmp_path / "out"))
    envelope = json.loads(capsys.readouterr().out)
    assert status == 3
    assert envelope["status"] == "artifact_error"
    assert envelope["diagnostics"][0]["code"] == "OPTIMIZATION_STUDY_INVALID"
    assert not (tmp_path / "out").exists()


def test_existing_output_and_unsupported_figure_are_export_errors(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    study = tmp_path / "study"
    output = tmp_path / "export"
    _saved_study(study)
    output.mkdir()
    (output / "keep.txt").write_text("preserve")
    assert run_export_optimization(_args(study, output)) == 7
    envelope = json.loads(capsys.readouterr().out)
    assert envelope["status"] == "export_error"
    assert (output / "keep.txt").read_text() == "preserve"
    assert (
        run_export_optimization(_args(study, tmp_path / "figures", figures="png")) == 7
    )
    envelope = json.loads(capsys.readouterr().out)
    assert envelope["diagnostics"][0]["code"] == (
        "EXPORT_OPTIMIZATION_FIGURE_UNAVAILABLE"
    )


def test_command_parser_routes_saved_study_export(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    study = tmp_path / "study"
    output = tmp_path / "export"
    _saved_study(study)
    assert (
        main(["export-optimization", str(study), "--output", str(output), "--pdf"]) == 0
    )
    manifest = json.loads(capsys.readouterr().out)
    assert manifest["artifact_type"] == "optimization_study"
    assert verify_optimization_export(output).result_id == manifest["result_id"]


def test_missing_pdf_extra_is_actionable_without_publishing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    study = tmp_path / "study"
    output = tmp_path / "export"
    _saved_study(study)
    original_import = builtins.__import__

    def missing_reportlab(name: str, *args: Any, **kwargs: Any) -> ModuleType:
        if name == "cryoopt.reporting.pdf_backend":
            raise ModuleNotFoundError("No module named 'reportlab'", name="reportlab")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing_reportlab)
    assert (
        main(["export-optimization", str(study), "--output", str(output), "--pdf"]) == 7
    )
    envelope = json.loads(capsys.readouterr().out)
    assert envelope["status"] == "export_error"
    assert envelope["diagnostics"][0]["code"] == (
        "EXPORT_OPTIMIZATION_PDF_DEPENDENCY_MISSING"
    )
    assert "cryoopt[pdf]" in envelope["diagnostics"][0]["message"]
    assert not output.exists()
