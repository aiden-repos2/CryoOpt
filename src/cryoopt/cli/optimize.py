"""Run and save one bounded optimization from pinned local inputs."""

import json
import os
from argparse import Namespace
from pathlib import Path

from cryoopt.application.optimization_bundle import (
    OptimizationBundleError,
    expected_input_refs,
    save_optimization_study,
)
from cryoopt.application.optimization_candidates import OptimizationInputError
from cryoopt.application.optimization_catalogs import (
    OptimizationCatalogError,
    load_optimization_catalogs,
    load_pinned_bundled_catalogs,
    project_scientific_fingerprint,
)
from cryoopt.application.optimization_workflow import run_optimization
from cryoopt.contracts.optimization_result import runless_failure_count
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.io.catalog_json import CatalogJsonError, read_catalog_file
from cryoopt.io.optimization_json import (
    OptimizationJsonError,
    read_optimization_problem,
)
from cryoopt.io.project_json import ProjectJsonError, read_system_project


def run_optimize(arguments: Namespace) -> int:
    """Require every exact input before evaluating or creating an output bundle."""
    try:
        problem = read_optimization_problem(arguments.problem)
        expected = {
            item.project_fingerprint: item for item in expected_input_refs(problem)
        }
        inputs: dict[str, SystemProjectV2] = {}
        source_paths: dict[str, Path] = {}
        for path in arguments.projects:
            project = read_system_project(path)
            if not isinstance(project, SystemProjectV2):
                raise OptimizationInputError("optimization inputs must be version two")
            fingerprint = project_scientific_fingerprint(project)
            reference = expected.get(fingerprint)
            if reference is None or reference.project_id != project.project_id:
                raise OptimizationInputError(
                    f"project {project.project_id} does not match a pinned input"
                )
            if fingerprint in inputs:
                raise OptimizationInputError(
                    f"project {project.project_id} was supplied more than once"
                )
            inputs[fingerprint] = project
            source_paths[fingerprint] = Path(path)
        missing = set(expected) - set(inputs)
        if missing:
            raise OptimizationInputError(
                f"{len(missing)} pinned input project(s) were not supplied"
            )
    except (OptimizationJsonError, OptimizationInputError, ProjectJsonError) as exc:
        _print_request_error(str(exc))
        return 3

    if os.path.lexists(arguments.output):
        raise OptimizationBundleError("optimization output directory already exists")
    try:
        files: dict[tuple[str, str], Path] = {}
        for raw_path in arguments.catalogs:
            path = Path(raw_path)
            try:
                manifest = read_catalog_file(path).manifest
            except (CatalogJsonError, OSError) as exc:
                raise OptimizationCatalogError(
                    "OPT_BUNDLED_FILE_INVALID",
                    f"catalog file {path} cannot be verified",
                ) from exc
            key = (manifest.catalog_id, manifest.catalog_version)
            if key in files:
                raise OptimizationCatalogError(
                    "OPT_BUNDLED_FILES_MISMATCH",
                    f"catalog {key[0]} {key[1]} was supplied more than once",
                )
            files[key] = path
        bundled = load_pinned_bundled_catalogs(problem, inputs, files)
        registry = load_optimization_catalogs(
            problem, inputs, source_paths, base_registry=bundled
        )
        study = run_optimization(
            problem,
            inputs,
            catalog_registry=registry,
            source_paths=source_paths,
            bundled_catalog_paths=files,
        )
    except OptimizationCatalogError as exc:
        _print_resource_error(exc)
        return 4
    except OptimizationInputError as exc:
        _print_request_error(str(exc))
        return 3
    save_optimization_study(arguments.output, study)
    result = study.result
    summary = {
        "status": result.completion_status,
        "result_id": result.result_id,
        "evaluated_count": result.evaluated_count,
        "feasible_count": sum(
            candidate.outcome == "feasible" for candidate in result.candidates
        ),
        "runless_failure_count": runless_failure_count(result),
        "selected_candidate_id": result.selected_candidate_id,
        "pareto_candidate_ids": result.pareto_candidate_ids,
        "output_directory": str(Path(arguments.output).resolve()),
    }
    if result.completion_status == "complete_unverified":
        summary["selection_note"] = (
            "Selection withheld: some choices have no checkable forward run. "
            "Inspect saved candidate failures."
        )
    print(json.dumps(summary, sort_keys=True))
    return 0


def _print_request_error(message: str) -> None:
    print(
        json.dumps(
            {
                "error_schema_version": 1,
                "status": "request_error",
                "exit_code": 3,
                "diagnostics": [
                    {
                        "code": "OPTIMIZATION_INPUT_INVALID",
                        "severity": "error",
                        "message": message,
                    }
                ],
            },
            sort_keys=True,
        )
    )


def _print_resource_error(error: OptimizationCatalogError) -> None:
    print(
        json.dumps(
            {
                "error_schema_version": 1,
                "status": "resource_error",
                "exit_code": 4,
                "diagnostics": [
                    {
                        "code": error.code,
                        "severity": "error",
                        "message": str(error),
                    }
                ],
            },
            sort_keys=True,
        )
    )


__all__ = ["run_optimize"]
