"""Portable, atomic storage of one optimization and its exact forward runs."""

import os
import shutil
import tempfile
from pathlib import Path

from cryoopt.application.optimization_bundle_catalogs import (
    bundled_catalog_paths,
    copy_catalog_resources,
    local_catalog_pins,
    verify_catalog_resources,
)
from cryoopt.application.optimization_catalogs import (
    bundled_catalog_pins,
    load_pinned_bundled_catalogs,
)
from cryoopt.application.optimization_study_validation import verify_optimization_study
from cryoopt.application.optimization_workflow import OptimizationStudy
from cryoopt.contracts.optimization_problem import InputProjectRef, OptimizationProblem
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.io.catalog_json import read_catalog_bytes
from cryoopt.io.optimization_json import (
    optimization_problem_json,
    optimization_result_json,
    read_optimization_problem,
    read_optimization_result,
)
from cryoopt.io.project_json import (
    canonical_project_json,
    load_system_project,
    read_project_bytes,
)
from cryoopt.io.run_json import analysis_run_json, load_analysis_run, read_run_bytes


class OptimizationBundleError(ValueError):
    """A saved study is incomplete, inconsistent or at an unsafe path."""


def expected_input_refs(problem: OptimizationProblem) -> tuple[InputProjectRef, ...]:
    if problem.mode == "generated_cable":
        assert problem.source_project is not None
        return (problem.source_project,)
    return tuple(option.project for option in problem.authored_designs)


def save_optimization_study(path: str | Path, study: OptimizationStudy) -> None:
    """Publish a complete study directory only after all members verify."""
    verify_optimization_study(study)
    destination = Path(path)
    if study.bundle_path is not None and destination.resolve(
        strict=False
    ).is_relative_to(study.bundle_path.resolve(strict=True)):
        raise OptimizationBundleError("destination is inside its source study")
    bundled_pins = bundled_catalog_pins(study.problem, study.input_projects)
    supplied = study.bundled_catalog_paths or {}
    load_pinned_bundled_catalogs(study.problem, study.input_projects, supplied)
    if os.path.lexists(destination):
        raise OptimizationBundleError("optimization study destination already exists")
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(
        tempfile.mkdtemp(prefix=f".{destination.name}.", dir=destination.parent)
    )
    try:
        (staging / "inputs").mkdir()
        (staging / "runs").mkdir()
        (staging / "problem.json").write_bytes(optimization_problem_json(study.problem))
        (staging / "result.json").write_bytes(
            optimization_result_json(study.problem, study.result)
        )
        for reference in expected_input_refs(study.problem):
            project = study.input_projects[reference.project_fingerprint]
            input_directory = _input_directory(staging, reference)
            input_directory.mkdir()
            _input_path(staging, reference).write_bytes(canonical_project_json(project))
            local_pins = local_catalog_pins(study.problem, reference, project)
            source_path = (
                study.source_paths.get(reference.project_fingerprint)
                if study.source_paths is not None
                else None
            )
            copy_catalog_resources(local_pins, source_path, input_directory, project)
        for run in study.runs:
            _run_path(staging, run.run_id).write_bytes(analysis_run_json(run))
        if bundled_pins:
            (staging / "bundled_catalogs").mkdir()
            for key, target in bundled_catalog_paths(staging, bundled_pins).items():
                target.write_bytes(read_catalog_bytes(supplied[key]))
        load_optimization_study(staging)
        if os.path.lexists(destination):
            raise OptimizationBundleError("optimization study destination appeared")
        os.rename(staging, destination)
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def load_optimization_study(path: str | Path) -> OptimizationStudy:
    """Check all saved members and rederive rankings from their linked runs."""
    directory = Path(path)
    _require_directory(directory)
    directory = directory.resolve(strict=True)
    basic = {"problem.json", "result.json", "inputs", "runs"}
    names = {member.name for member in directory.iterdir()}
    if names not in (basic, basic | {"bundled_catalogs"}):
        raise OptimizationBundleError("optimization study has missing or extra members")
    _require_members(directory, names)
    problem = read_optimization_problem(directory / "problem.json")
    result = read_optimization_result(directory / "result.json", problem)
    input_refs = expected_input_refs(problem)
    expected_inputs = {_input_name(ref) for ref in input_refs}
    run_ids = {
        ref.run_id for candidate in result.candidates for ref in candidate.case_runs
    }
    _require_members(directory / "inputs", expected_inputs)
    _require_members(directory / "runs", {f"{run_id}.json" for run_id in run_ids})
    inputs: dict[str, SystemProjectV2] = {}
    source_paths: dict[str, Path] = {}
    for reference in input_refs:
        input_directory = _input_directory(directory, reference)
        _require_directory(input_directory)
        data = read_project_bytes(_input_path(directory, reference))
        loaded = load_system_project(data)
        if not isinstance(loaded, SystemProjectV2):
            raise OptimizationBundleError("optimization input must be version two")
        local_pins = local_catalog_pins(problem, reference, loaded)
        verify_catalog_resources(local_pins, input_directory)
        inputs[reference.project_fingerprint] = loaded
        source_paths[reference.project_fingerprint] = _input_path(directory, reference)
    bundled_pins = bundled_catalog_pins(problem, inputs)
    _require_members(
        directory, basic | ({"bundled_catalogs"} if bundled_pins else set())
    )
    bundled_paths = bundled_catalog_paths(directory, bundled_pins)
    if bundled_pins:
        _require_members(
            directory / "bundled_catalogs",
            {path.name for path in bundled_paths.values()},
        )
    load_pinned_bundled_catalogs(problem, inputs, bundled_paths)
    runs: list[AnalysisRunV2] = []
    for run_id in sorted(run_ids):
        loaded_run = load_analysis_run(read_run_bytes(_run_path(directory, run_id)))
        if not isinstance(loaded_run, AnalysisRunV2):
            raise OptimizationBundleError("optimization run must be version two")
        runs.append(loaded_run)
    study = OptimizationStudy(
        problem,
        inputs,
        result,
        tuple(runs),
        source_paths,
        bundled_paths,
        directory,
    )
    verify_optimization_study(study)
    return study


def _input_name(reference: InputProjectRef) -> str:
    return reference.project_fingerprint.removeprefix("sha256:")


def _input_path(directory: Path, reference: InputProjectRef) -> Path:
    return _input_directory(directory, reference) / "project.json"


def _input_directory(directory: Path, reference: InputProjectRef) -> Path:
    return directory / "inputs" / _input_name(reference)


def _run_path(directory: Path, run_id: str) -> Path:
    return directory / "runs" / f"{run_id}.json"


def _require_directory(path: Path) -> None:
    if path.is_symlink() or not path.is_dir():
        raise OptimizationBundleError("optimization study directory is unavailable")


def _require_members(path: Path, names: set[str]) -> None:
    _require_directory(path)
    members = tuple(path.iterdir())
    if {member.name for member in members} != names:
        raise OptimizationBundleError("optimization study has missing or extra members")
    if any(member.is_symlink() for member in members):
        raise OptimizationBundleError("optimization study cannot contain symlinks")


__all__ = [
    "OptimizationBundleError",
    "expected_input_refs",
    "load_optimization_study",
    "save_optimization_study",
]
