"""Exercise the installed optimizer through its Python and CLI boundaries."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from cryoopt import (
    AuthoredDesignOption,
    InputProjectRef,
    MetricTarget,
    OptimizationObjective,
    OptimizationProblem,
    SystemProjectV2,
    export_optimization_study,
    load_optimization_study,
    optimization_problem_json,
    run_optimization,
    save_optimization_study,
    verify_optimization_export,
)
from cryoopt.application.optimization_catalogs import project_scientific_fingerprint
from cryoopt.application.reference_projects import load_reference_project
from cryoopt.io.project_json import canonical_project_json


def _inputs(directory: Path) -> tuple[OptimizationProblem, SystemProjectV2, str]:
    document = json.loads(canonical_project_json(load_reference_project()))
    document["schema_version"] = 2
    document["scenarios"][0]["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "installed-smoke",
        "kind": "nominal",
        "required_for_design": True,
        "required_stage_ids": ["stage-4k"],
    }
    project = SystemProjectV2.model_validate_json(json.dumps(document), strict=True)
    fingerprint = project_scientific_fingerprint(project)
    case = project.scenarios[0].operating_case
    assert case is not None
    problem = OptimizationProblem(
        problem_id="installed-smoke-selection",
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
    (directory / "project.json").write_bytes(canonical_project_json(project))
    (directory / "problem.json").write_bytes(optimization_problem_json(problem))
    return problem, project, fingerprint


def _cli(command: str, *arguments: str) -> dict[str, Any]:
    completed = subprocess.run(
        [sys.executable, "-m", "cryoopt", command, *arguments],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode:
        raise RuntimeError(f"installed {command} exited with {completed.returncode}")
    payload = json.loads(completed.stdout)
    if not isinstance(payload, dict):
        raise RuntimeError(f"installed {command} returned a non-object")
    return payload


def run_optimization_smoke(directory: Path) -> dict[str, Any]:
    directory.mkdir()
    problem, project, fingerprint = _inputs(directory)
    api_study = run_optimization(problem, {fingerprint: project})
    api_path = directory / "api-study"
    save_optimization_study(api_path, api_study)
    reopened_api = load_optimization_study(api_path)
    if reopened_api.result != api_study.result:
        raise RuntimeError("Python optimization changed during save and reopen")
    api_export_path = directory / "api-export"
    api_export = export_optimization_study(reopened_api, api_export_path)
    if verify_optimization_export(api_export_path) != api_export:
        raise RuntimeError("Python optimization export did not verify")

    cli_path = directory / "cli-study"
    summary = _cli(
        "optimize",
        str(directory / "problem.json"),
        "--project",
        str(directory / "project.json"),
        "--output",
        str(cli_path),
    )
    reopened_cli = load_optimization_study(cli_path)
    cli_export_path = directory / "cli-export"
    manifest = _cli(
        "export-optimization",
        str(cli_path),
        "--output",
        str(cli_export_path),
    )
    verified = verify_optimization_export(cli_export_path)
    if manifest != verified.model_dump(mode="json", exclude_none=True):
        raise RuntimeError("CLI optimization export did not verify")
    if (
        summary.get("status") != "complete"
        or summary.get("evaluated_count") != 1
        or reopened_cli.result.selected_candidate_id
        != api_study.result.selected_candidate_id
        or reopened_cli.result.candidates[0].objectives
        != api_study.result.candidates[0].objectives
    ):
        raise RuntimeError("installed optimizer interfaces disagree")
    return {
        "optimization_api": api_study.result.completion_status,
        "optimization_cli": summary["status"],
        "optimization_evaluated_count": summary["evaluated_count"],
        "optimization_export": "verified",
        "optimization_reopen": "verified",
        "optimization_selected_candidate_id": summary["selected_candidate_id"],
    }
