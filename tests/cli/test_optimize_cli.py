"""The CLI uses the public optimization service and exact pinned projects."""

import csv
import json
from pathlib import Path
from shutil import copyfile

import pytest
from tests.conftest import ROOT

import cryoopt.application.optimization_evaluation as optimization_evaluation
from cryoopt import (
    AuthoredDesignOption,
    InputProjectRef,
    MetricTarget,
    OptimizationConstraint,
    OptimizationObjective,
    OptimizationProblem,
    OptimizationStudy,
    load_optimization_study,
    run_optimization,
)
from cryoopt.application.optimization_catalogs import load_optimization_catalogs
from cryoopt.cli.app import main
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.io.catalog_json import catalog_content_hash
from cryoopt.io.fingerprints import input_fingerprint
from cryoopt.io.optimization_json import optimization_problem_json
from cryoopt.io.project_json import canonical_project_json
from cryoopt.normalization.project import normalize_authored_project


def _inputs(
    directory: Path, reference_bytes: bytes, *, no_feasible: bool = False
) -> tuple[Path, Path, OptimizationProblem]:
    document = json.loads(reference_bytes)
    document["schema_version"] = 2
    document["scenarios"][0]["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "reference-workload",
        "kind": "nominal",
        "required_for_design": True,
        "required_stage_ids": ["stage-4k"],
    }
    project = SystemProjectV2.model_validate_json(json.dumps(document), strict=True)
    fingerprint = input_fingerprint(normalize_authored_project(project))
    case = project.scenarios[0].operating_case
    assert case is not None
    problem = OptimizationProblem(
        problem_id="reference-selection",
        mode="authored",
        authored_designs=(
            AuthoredDesignOption(
                option_id="reference",
                project=InputProjectRef(
                    project_id=project.project_id,
                    project_fingerprint=fingerprint,
                ),
            ),
        ),
        required_cases=(case,),
        objectives=(
            OptimizationObjective(
                metric=MetricTarget(
                    metric_id="stage_cooling_required_w",
                    case_id="nominal",
                    target_id="stage-4k",
                ),
                direction="min",
            ),
        ),
    )
    if no_feasible:
        problem = problem.model_copy(
            update={
                "constraints": (
                    OptimizationConstraint(
                        constraint_id="impossible-margin",
                        metric=MetricTarget(
                            metric_id="stage_margin_w",
                            case_id="nominal",
                            target_id="stage-4k",
                        ),
                        relation="ge",
                        bound=1.0e9,
                    ),
                )
            }
        )
    problem_path = directory / "problem.json"
    project_path = directory / "project.json"
    problem_path.write_bytes(optimization_problem_json(problem))
    project_path.write_bytes(canonical_project_json(project))
    return problem_path, project_path, problem


@pytest.mark.parametrize("no_feasible", (False, True), ids=("feasible", "no-feasible"))
def test_optimize_command_saves_reopens_and_exports_shared_study(
    tmp_path: Path,
    reference_bytes: bytes,
    capsys: pytest.CaptureFixture[str],
    no_feasible: bool,
) -> None:
    problem_path, project_path, problem = _inputs(
        tmp_path, reference_bytes, no_feasible=no_feasible
    )
    output = tmp_path / "study"

    exit_code = main(
        [
            "optimize",
            str(problem_path),
            "--project",
            str(project_path),
            "--output",
            str(output),
        ]
    )
    summary = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert summary["status"] == "complete"
    assert summary["evaluated_count"] == 1
    assert summary["feasible_count"] == (0 if no_feasible else 1)
    assert (summary["selected_candidate_id"] is None) is no_feasible
    assert summary["output_directory"] == str(output.resolve())
    study = load_optimization_study(output)
    assert isinstance(study, OptimizationStudy)
    assert study.problem == problem
    assert study.result.result_id == summary["result_id"]
    assert study.result.selected_candidate_id == summary["selected_candidate_id"]
    assert run_optimization is not None
    if not no_feasible:
        return
    assert [item.outcome for item in study.result.candidates] == ["infeasible"]
    export_path = tmp_path / "export"
    assert (
        main(
            [
                "export-optimization",
                str(output),
                "--output",
                str(export_path),
            ]
        )
        == 0
    )
    capsys.readouterr()
    with (export_path / "optimization_candidates.csv").open(newline="") as handle:
        candidate_rows = tuple(csv.DictReader(handle))
    report = json.loads((export_path / "optimization_report.json").read_text())
    assert [(row["outcome"], row["is_solution"]) for row in candidate_rows] == [
        ("infeasible", "false")
    ]
    assert report["sections"][2]["tables"][0]["rows"] == []
    assert "No eligible design" in " ".join(report["sections"][2]["notes"])


def test_interrupted_command_does_not_publish_a_partial_study(
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    problem_path, project_path, _ = _inputs(tmp_path, reference_bytes)
    output = tmp_path / "interrupted-study"

    def interrupt(*_args: object, **_kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("cryoopt.cli.optimize.run_optimization", interrupt)
    with pytest.raises(KeyboardInterrupt):
        main(
            [
                "optimize",
                str(problem_path),
                "--project",
                str(project_path),
                "--output",
                str(output),
            ]
        )
    assert not output.exists()


def test_runless_command_saves_unverified_study_without_a_winner(
    tmp_path: Path,
    reference_bytes: bytes,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    problem_path, project_path, _ = _inputs(tmp_path, reference_bytes)

    def fail_analysis(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("forward run unavailable")

    monkeypatch.setattr(optimization_evaluation, "analyze_project_bytes", fail_analysis)
    output = tmp_path / "unverified-study"
    assert (
        main(
            [
                "optimize",
                str(problem_path),
                "--project",
                str(project_path),
                "--output",
                str(output),
            ]
        )
        == 0
    )
    summary = json.loads(capsys.readouterr().out)
    assert summary["status"] == "complete_unverified"
    assert summary["selected_candidate_id"] is None
    assert summary["pareto_candidate_ids"] == []
    assert "Selection withheld" in summary["selection_note"]
    reopened = load_optimization_study(output)
    assert reopened.result.completion_status == "complete_unverified"
    assert reopened.result.candidates[0].outcome == "evaluation_failed"


def test_optimize_rejects_missing_or_duplicate_pinned_inputs_before_output(
    tmp_path: Path,
    reference_bytes: bytes,
    capsys: pytest.CaptureFixture[str],
) -> None:
    problem_path, project_path, _ = _inputs(tmp_path, reference_bytes)
    other = tmp_path / "other.json"
    changed = json.loads(project_path.read_text())
    changed["project_id"] = "other-project"
    other.write_text(json.dumps(changed), encoding="utf-8")

    for paths in ((str(project_path), str(project_path)), (str(other),)):
        output = tmp_path / f"study-{len(paths)}"
        argv = ["optimize", str(problem_path)]
        for path in paths:
            argv.extend(("--project", path))
        argv.extend(("--output", str(output)))
        assert main(argv) == 3
        assert json.loads(capsys.readouterr().out)["status"] == "request_error"
        assert not output.exists()


def test_optimize_preserves_existing_output_directory(
    tmp_path: Path,
    reference_bytes: bytes,
    capsys: pytest.CaptureFixture[str],
) -> None:
    problem_path, project_path, _ = _inputs(tmp_path, reference_bytes)
    output = tmp_path / "existing"
    output.mkdir()
    sentinel = output / "keep.txt"
    sentinel.write_text("unchanged", encoding="utf-8")

    exit_code = main(
        [
            "optimize",
            str(problem_path),
            "--project",
            str(project_path),
            "--output",
            str(output),
        ]
    )

    assert exit_code == 7
    assert json.loads(capsys.readouterr().out)["status"] == "output_error"
    assert sentinel.read_text(encoding="utf-8") == "unchanged"


def test_local_pinned_catalogs_are_loaded_before_search(tmp_path: Path) -> None:
    example = ROOT / "examples/golden/gld_009"
    document = json.loads((example / "project.json").read_text(encoding="utf-8"))
    document["schema_version"] = 2
    document["scenarios"][0]["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "catalog-workload",
        "kind": "nominal",
        "required_for_design": True,
        "required_stage_ids": ["stage-4k"],
    }
    project = SystemProjectV2.model_validate_json(json.dumps(document), strict=True)
    path = tmp_path / "project.json"
    path.write_bytes(canonical_project_json(project))
    copyfile(example / "catalog.json", tmp_path / "catalog.json")
    fingerprint = input_fingerprint(normalize_authored_project(project))
    case = project.scenarios[0].operating_case
    assert case is not None
    problem = OptimizationProblem(
        problem_id="catalog-selection",
        mode="authored",
        authored_designs=(
            AuthoredDesignOption(
                option_id="catalog-design",
                project=InputProjectRef(
                    project_id=project.project_id,
                    project_fingerprint=fingerprint,
                ),
            ),
        ),
        required_cases=(case,),
        objectives=(
            OptimizationObjective(
                metric=MetricTarget(
                    metric_id="stage_margin_w",
                    case_id="nominal",
                    target_id="stage-4k",
                ),
                direction="max",
            ),
        ),
    )

    registry = load_optimization_catalogs(
        problem, {fingerprint: project}, {fingerprint: path}
    )
    assert len(registry.snapshots) == 1
    assert registry.snapshots[0].manifest == project.catalog_manifests[0]


def test_optimize_accepts_only_explicit_pinned_bundled_catalog(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    example = ROOT / "examples/golden/gld_009"
    document = json.loads((example / "project.json").read_text())
    catalog = json.loads((example / "catalog.json").read_text())
    manifest = catalog["manifest"]
    manifest["source_kind"] = "bundled"
    manifest.pop("resource_path")
    manifest["content_hash"] = catalog_content_hash(catalog)
    document["catalog_manifests"] = [manifest]
    document["schema_version"] = 2
    document["scenarios"][0]["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "fixed-payload",
        "kind": "nominal",
        "required_for_design": True,
        "required_stage_ids": ["stage-4k"],
    }
    project = SystemProjectV2.model_validate_json(json.dumps(document), strict=True)
    fingerprint = input_fingerprint(normalize_authored_project(project))
    case = project.scenarios[0].operating_case
    assert case is not None
    problem = OptimizationProblem(
        problem_id="bundled-catalog-study",
        mode="authored",
        authored_designs=(
            AuthoredDesignOption(
                option_id="design",
                project=InputProjectRef(
                    project_id=project.project_id,
                    project_fingerprint=fingerprint,
                ),
            ),
        ),
        required_cases=(case,),
        objectives=(
            OptimizationObjective(
                metric=MetricTarget(
                    metric_id="stage_margin_w",
                    case_id="nominal",
                    target_id="stage-4k",
                ),
                direction="max",
            ),
        ),
    )
    problem_path = tmp_path / "problem.json"
    project_path = tmp_path / "project.json"
    catalog_path = tmp_path / "catalog.json"
    problem_path.write_bytes(optimization_problem_json(problem))
    project_path.write_bytes(canonical_project_json(project))
    catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
    output = tmp_path / "study"
    argv = [
        "optimize",
        str(problem_path),
        "--project",
        str(project_path),
        "--output",
        str(output),
    ]
    assert main(argv) == 4
    assert not output.exists()
    assert json.loads(capsys.readouterr().out)["status"] == "resource_error"
    assert main([*argv, "--catalog", str(catalog_path)]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "complete"
    assert load_optimization_study(output).result.completion_status == "complete"
