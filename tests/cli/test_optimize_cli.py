"""The CLI uses the public optimization service and exact pinned projects."""

import json
from pathlib import Path
from shutil import copyfile

import pytest
from tests.conftest import ROOT

from cryoopt import (
    AuthoredDesignOption,
    InputProjectRef,
    MetricTarget,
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
    directory: Path, reference_bytes: bytes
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
    problem_path = directory / "problem.json"
    project_path = directory / "project.json"
    problem_path.write_bytes(optimization_problem_json(problem))
    project_path.write_bytes(canonical_project_json(project))
    return problem_path, project_path, problem


def test_optimize_command_saves_and_reopens_shared_study(
    tmp_path: Path,
    reference_bytes: bytes,
    capsys: pytest.CaptureFixture[str],
) -> None:
    problem_path, project_path, problem = _inputs(tmp_path, reference_bytes)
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
    assert summary["output_directory"] == str(output.resolve())
    study = load_optimization_study(output)
    assert isinstance(study, OptimizationStudy)
    assert study.problem == problem
    assert study.result.result_id == summary["result_id"]
    assert study.result.selected_candidate_id == summary["selected_candidate_id"]
    assert run_optimization is not None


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
