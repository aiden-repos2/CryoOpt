"""Saved optimization studies retain exact choices and linked run values."""

import csv
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from tests.integration._optimization_support import (
    cable_document,
    generated_problem,
    required_cases,
)
from tests.integration._optimization_support import (
    project as cable_project,
)
from tests.integration._optimization_support import (
    ref as cable_ref,
)

from cryoopt.application import optimization_evaluation
from cryoopt.application.analyze_project import AnalysisOutcome, analyze_project_bytes
from cryoopt.application.optimization_bundle import (
    load_optimization_study,
    save_optimization_study,
)
from cryoopt.application.optimization_candidate_results import candidate_result
from cryoopt.application.optimization_candidates import materialize_candidates
from cryoopt.application.optimization_catalogs import load_optimization_catalogs
from cryoopt.application.optimization_export import (
    export_optimization_study,
    verify_optimization_export,
)
from cryoopt.application.optimization_study_validation import (
    OptimizationStudyError,
    verify_optimization_study,
)
from cryoopt.application.optimization_workflow import (
    OptimizationStudy,
    run_optimization,
)
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.catalog import CatalogManifestReference, RecordReference
from cryoopt.contracts.diagnostics import Diagnostic, Severity
from cryoopt.contracts.optimization_problem import (
    AuthoredDesignOption,
    ConstructionOption,
    CountOption,
    InputProjectRef,
    MetricTarget,
    OptimizationConstraint,
    OptimizationObjective,
    OptimizationProblem,
)
from cryoopt.contracts.optimization_result import CandidateResult
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.io.catalog_json import catalog_content_hash
from cryoopt.io.fingerprints import input_fingerprint
from cryoopt.io.optimization_integrity import seal_optimization_result
from cryoopt.io.optimization_json import OptimizationJsonError, load_optimization_result
from cryoopt.io.project_json import canonical_project_json
from cryoopt.normalization.project import normalize_authored_project

ROOT = Path(__file__).resolve().parents[2]


def _project(
    reference_bytes: bytes, *, project_id: str, area: float
) -> SystemProjectV2:
    document = json.loads(reference_bytes)
    document["schema_version"] = 2
    document["project_id"] = project_id
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    scenario = document["scenarios"][0]
    scenario["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "same-workload",
        "kind": "nominal",
        "required_for_design": True,
        "required_stage_ids": ["stage-4k"],
    }
    scenario["system"]["thermal_paths"][0]["area"]["value"] = area
    return SystemProjectV2.model_validate_json(json.dumps(document), strict=True)


def _study(reference_bytes: bytes) -> OptimizationStudy:
    projects = (
        _project(reference_bytes, project_id="larger-support", area=0.0001),
        _project(reference_bytes, project_id="smaller-support", area=0.00005),
    )
    pins = tuple(
        InputProjectRef(
            project_id=project.project_id,
            project_fingerprint=input_fingerprint(normalize_authored_project(project)),
        )
        for project in projects
    )
    problem = OptimizationProblem(
        problem_id="support-choice",
        mode="authored",
        authored_designs=(
            AuthoredDesignOption(option_id="large", project=pins[0]),
            AuthoredDesignOption(option_id="small", project=pins[1]),
        ),
        required_cases=(required_cases(projects[0])[0],),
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
    inputs = dict(zip((pin.project_fingerprint for pin in pins), projects, strict=True))
    return run_optimization(problem, inputs)


def test_authored_study_save_reopen_and_selects_lower_load(
    reference_bytes: bytes, tmp_path: Path
) -> None:
    study = _study(reference_bytes)
    assert study.result.completion_status == "complete"
    assert study.result.selected_candidate_id is not None
    selected = next(
        item
        for item in study.result.candidates
        if item.candidate_id == study.result.selected_candidate_id
    )
    assert selected.assignment[0].option_id == "small"
    assert all(item.outcome == "feasible" for item in study.result.candidates)
    verify_optimization_study(study)
    destination = tmp_path / "study"
    save_optimization_study(destination, study)
    reopened = load_optimization_study(destination)
    assert reopened.result == study.result
    assert len(reopened.runs) == 2


def test_wrong_resealed_winner_is_rejected(reference_bytes: bytes) -> None:
    study = _study(reference_bytes)
    loser = next(
        item.candidate_id
        for item in study.result.candidates
        if item.candidate_id != study.result.selected_candidate_id
    )
    wrong = seal_optimization_result(
        study.problem, study.result.model_copy(update={"selected_candidate_id": loser})
    )
    with pytest.raises(OptimizationStudyError, match="exact ranking"):
        verify_optimization_study(
            OptimizationStudy(study.problem, study.input_projects, wrong, study.runs)
        )


def test_resealed_metric_value_is_rejected(reference_bytes: bytes) -> None:
    study = _study(reference_bytes)
    first = study.result.candidates[0]
    changed_metric = first.objectives[0].model_copy(update={"value": 0.0})
    changed_candidate = first.model_copy(update={"objectives": (changed_metric,)})
    changed_rows = (changed_candidate, *study.result.candidates[1:])
    changed = seal_optimization_result(
        study.problem, study.result.model_copy(update={"candidates": changed_rows})
    )
    with pytest.raises(OptimizationStudyError, match="linked run values"):
        verify_optimization_study(
            OptimizationStudy(study.problem, study.input_projects, changed, study.runs)
        )


def test_zero_run_failure_cannot_keep_an_objective_value(
    reference_bytes: bytes,
) -> None:
    study = _study(reference_bytes)
    first = study.result.candidates[0]
    with pytest.raises(ValueError, match="without runs cannot contain measured"):
        CandidateResult(
            candidate_id=first.candidate_id,
            assignment=first.assignment,
            source_project_fingerprint=first.source_project_fingerprint,
            objectives=first.objectives,
            outcome="evaluation_failed",
            reason="simulated failure",
            diagnostics=(
                Diagnostic(
                    code="OPT_EVALUATION_FAILED",
                    severity=Severity.ERROR,
                    message="simulated failure",
                ),
            ),
        )


def test_runless_failure_cannot_remove_true_winner(
    reference_bytes: bytes,
) -> None:
    study = _study(reference_bytes)
    winner_id = study.result.selected_candidate_id
    assert winner_id is not None
    winner_index = next(
        index
        for index, item in enumerate(study.result.candidates)
        if item.candidate_id == winner_id
    )
    draft = materialize_candidates(study.problem, study.input_projects)[winner_index]
    failure = candidate_result(
        study.problem,
        draft,
        (),
        (),
        "evaluation_failed",
        "simulated failure",
        (
            Diagnostic(
                code="OPT_EVALUATION_FAILED",
                severity=Severity.ERROR,
                message="simulated failure",
            ),
        ),
    )
    changed_rows = list(study.result.candidates)
    changed_rows[winner_index] = failure
    loser_id = next(
        item.candidate_id for item in changed_rows if item.outcome == "feasible"
    )
    changed = seal_optimization_result(
        study.problem,
        study.result.model_copy(
            update={
                "candidates": tuple(changed_rows),
                "selected_candidate_id": loser_id,
            }
        ),
    )
    winner_runs = {
        item.run_id for item in study.result.candidates[winner_index].case_runs
    }
    surviving = tuple(run for run in study.runs if run.run_id not in winner_runs)
    with pytest.raises(
        OptimizationStudyError,
        match="materializable candidate lacks verifiable forward runs",
    ):
        verify_optimization_study(
            OptimizationStudy(study.problem, study.input_projects, changed, surviving)
        )


def test_unverified_study_rejects_a_ranked_winner(
    reference_bytes: bytes,
) -> None:
    study = _study(reference_bytes)
    draft = materialize_candidates(study.problem, study.input_projects)[0]
    failure = candidate_result(
        study.problem,
        draft,
        (),
        (),
        "evaluation_failed",
        "simulated failure",
        (
            Diagnostic(
                code="OPT_EVALUATION_FAILED",
                severity=Severity.ERROR,
                message="simulated failure",
            ),
        ),
    )
    with pytest.raises(ValueError, match="unverified study cannot select"):
        study.result.model_copy(
            update={
                "candidates": (failure, study.result.candidates[1]),
                "completion_status": "complete_unverified",
            }
        )


def test_unverified_state_requires_an_actual_runless_row(
    reference_bytes: bytes,
) -> None:
    study = _study(reference_bytes)
    with pytest.raises(ValueError, match="diagnosed failed choice"):
        study.result.model_copy(
            update={
                "completion_status": "complete_unverified",
                "selected_candidate_id": None,
            }
        )


def test_resealed_missing_run_opens_only_as_unverified(
    reference_bytes: bytes,
    tmp_path: Path,
) -> None:
    study = _study(reference_bytes)
    winner_id = study.result.selected_candidate_id
    assert winner_id is not None
    index = next(
        position
        for position, row in enumerate(study.result.candidates)
        if row.candidate_id == winner_id
    )
    draft = materialize_candidates(study.problem, study.input_projects)[index]
    failure = candidate_result(
        study.problem,
        draft,
        (),
        (),
        "evaluation_failed",
        "recorded failure cannot be independently confirmed",
        (
            Diagnostic(
                code="OPT_EVALUATION_FAILED",
                severity=Severity.ERROR,
                message="recorded failure cannot be independently confirmed",
            ),
        ),
    )
    candidates = list(study.result.candidates)
    candidates[index] = failure
    changed = seal_optimization_result(
        study.problem,
        study.result.model_copy(
            update={
                "candidates": tuple(candidates),
                "selected_candidate_id": None,
                "completion_status": "complete_unverified",
            }
        ),
    )
    removed = {run.run_id for run in study.result.candidates[index].case_runs}
    remaining = tuple(run for run in study.runs if run.run_id not in removed)
    altered = OptimizationStudy(study.problem, study.input_projects, changed, remaining)
    destination = tmp_path / "recorded-failure"
    save_optimization_study(destination, altered)
    reopened = load_optimization_study(destination)
    assert reopened.result.completion_status == "complete_unverified"
    assert reopened.result.selected_candidate_id is None
    assert reopened.result.pareto_candidate_ids == ()


def test_legitimate_runless_failure_saves_without_selection(
    reference_bytes: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_analysis(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("unavailable analysis resource")

    monkeypatch.setattr(optimization_evaluation, "analyze_project_bytes", fail_analysis)
    study = _study(reference_bytes)
    assert all(
        item.outcome == "evaluation_failed" and item.diagnostics
        for item in study.result.candidates
    )
    assert study.result.completion_status == "complete_unverified"
    assert study.result.selected_candidate_id is None
    assert study.result.pareto_candidate_ids == ()
    destination = tmp_path / "unverifiable-study"
    save_optimization_study(destination, study)
    reopened = load_optimization_study(destination)
    assert reopened.result == study.result
    assert reopened.runs == ()


def test_unverified_failure_cannot_claim_different_missing_values(
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_analysis(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("unavailable analysis resource")

    monkeypatch.setattr(optimization_evaluation, "analyze_project_bytes", fail_analysis)
    study = _study(reference_bytes)
    first = study.result.candidates[0]
    wrong = first.model_copy(
        update={
            "objectives": tuple(
                value.model_copy(update={"missing_reason": "fabricated reason"})
                for value in first.objectives
            )
        }
    )
    changed = seal_optimization_result(
        study.problem,
        study.result.model_copy(
            update={"candidates": (wrong, study.result.candidates[1])}
        ),
    )
    with pytest.raises(OptimizationStudyError, match="missing-value placeholders"):
        verify_optimization_study(
            OptimizationStudy(study.problem, study.input_projects, changed, study.runs)
        )


def test_mixed_runless_failure_preserves_verified_values_but_withholds_winner(
    reference_bytes: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_one(data: bytes, **kwargs: Any) -> AnalysisOutcome:
        if kwargs["source_name"] == "candidate-0001.json":
            raise RuntimeError("unavailable analysis resource")
        return analyze_project_bytes(data, **kwargs)

    monkeypatch.setattr(optimization_evaluation, "analyze_project_bytes", fail_one)
    study = _study(reference_bytes)
    failed, verified = study.result.candidates
    assert study.result.completion_status == "complete_unverified"
    assert failed.case_runs == () and failed.objectives[0].value is None
    assert verified.outcome == "feasible" and verified.objectives[0].value is not None
    assert study.result.selected_candidate_id is None
    assert study.result.pareto_candidate_ids == ()
    destination = tmp_path / "mixed-study"
    save_optimization_study(destination, study)
    reopened = load_optimization_study(destination)
    assert reopened.result == study.result
    assert len(reopened.runs) == 1
    exported = tmp_path / "mixed-export"
    manifest = export_optimization_study(reopened, exported)
    assert verify_optimization_export(exported) == manifest
    assert manifest.completion_status == "complete_unverified"
    with (exported / "optimization_candidates.csv").open(newline="") as handle:
        rows = tuple(csv.DictReader(handle))
    assert {row["study_status"] for row in rows} == {"complete_unverified"}
    assert all(row["is_solution"] == "false" for row in rows)
    assert rows[0]["objective_1_value"] == ""
    assert rows[1]["objective_1_value"] != ""


@pytest.mark.parametrize("pareto", [False, True])
def test_late_failure_with_heat_limit_roundtrips_without_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pareto: bool
) -> None:
    source = cable_project(cable_document(two_cases=True))
    problem = generated_problem(
        source,
        counts=(
            CountOption(option_id="a", count=2),
            CountOption(option_id="b", count=3),
        ),
    )
    heat = problem.objectives[0].metric
    limit = OptimizationConstraint(
        constraint_id="max-heat", metric=heat, relation="le", bound=0.002
    )
    objectives = problem.objectives
    if pareto:
        margin = heat.model_copy(update={"metric_id": "stage_margin_w"})
        objectives += (OptimizationObjective(metric=margin, direction="max"),)
    problem = problem.model_copy(
        update={"constraints": (limit,), "objectives": objectives}
    )

    def fail_last(data: bytes, **kwargs: Any) -> AnalysisOutcome:
        if (
            kwargs["source_name"] == "candidate-0002.json"
            and kwargs["scenario_id"] == "adverse-scenario"
        ):
            raise RuntimeError("synthetic late failure")
        return analyze_project_bytes(data, **kwargs)

    monkeypatch.setattr(optimization_evaluation, "analyze_project_bytes", fail_last)
    study = run_optimization(problem, {cable_ref(source).project_fingerprint: source})
    first, failed = study.result.candidates
    assert first.outcome == "feasible" and len(first.case_runs) == 2
    assert failed.outcome == "evaluation_failed" and failed.case_runs == ()
    assert failed.constraints[0].met is None
    assert study.result.completion_status == "complete_unverified"
    assert study.result.selected_candidate_id is None
    assert study.result.pareto_candidate_ids == ()

    destination = tmp_path / "late-failure"
    save_optimization_study(destination, study)
    reopened = load_optimization_study(destination)
    assert reopened.result == study.result
    assert len(reopened.runs) == 2
    saved = json.loads((destination / "result.json").read_bytes())
    assert "selected_candidate_id" not in saved
    assert saved["candidates"][1]["constraints"][0].pop("met") is None
    with pytest.raises(OptimizationJsonError):
        load_optimization_result(json.dumps(saved).encode(), problem)


def test_unknown_case_requirements_roundtrip_without_a_limit(tmp_path: Path) -> None:
    document = cable_document()
    document["scenarios"][0]["system"]["nodes"][1]["capacity"] = None
    source = cable_project(document)
    study = run_optimization(
        generated_problem(source), {cable_ref(source).project_fingerprint: source}
    )
    assert study.result.candidates[0].case_runs[0].overall_requirements_met is None
    destination = tmp_path / "unknown"
    save_optimization_study(destination, study)
    assert load_optimization_study(destination).result == study.result


def test_cancelled_study_contains_no_partial_rows(
    reference_bytes: bytes, tmp_path: Path
) -> None:
    ready = _study(reference_bytes)
    cancelled = run_optimization(
        ready.problem, ready.input_projects, cancelled=lambda: True
    )
    assert cancelled.result.completion_status == "cancelled"
    assert cancelled.result.candidates == ()
    assert cancelled.runs == ()
    destination = tmp_path / "cancelled"
    save_optimization_study(destination, cancelled)
    assert load_optimization_study(destination).result == cancelled.result


def test_generated_two_case_study_keeps_infeasible_choice(
    tmp_path: Path,
) -> None:
    source = cable_project(cable_document(two_cases=True))
    pin = cable_ref(source)
    problem = generated_problem(
        source,
        counts=(
            CountOption(option_id="one", count=1),
            CountOption(option_id="two", count=2),
        ),
    )
    study = run_optimization(problem, {pin.project_fingerprint: source})
    assert [item.outcome for item in study.result.candidates] == [
        "infeasible",
        "feasible",
    ]
    assert study.result.selected_candidate_id == study.result.candidates[1].candidate_id
    destination = tmp_path / "generated"
    save_optimization_study(destination, study)
    assert load_optimization_study(destination).result == study.result


def test_no_feasible_design_has_no_fallback_winner(tmp_path: Path) -> None:
    source = cable_project(cable_document())
    pin = cable_ref(source)
    problem = generated_problem(
        source, counts=(CountOption(option_id="too-few", count=1),)
    )
    study = run_optimization(problem, {pin.project_fingerprint: source})
    assert study.result.candidates[0].outcome == "infeasible"
    assert study.result.selected_candidate_id is None
    destination = tmp_path / "no-feasible"
    save_optimization_study(destination, study)
    assert load_optimization_study(destination).result == study.result


def test_missing_or_modified_run_is_rejected(
    reference_bytes: bytes, tmp_path: Path
) -> None:
    destination = tmp_path / "study"
    save_optimization_study(destination, _study(reference_bytes))
    run_file = next((destination / "runs").iterdir())
    original = run_file.read_bytes()
    run_file.unlink()
    with pytest.raises(ValueError, match="missing or extra"):
        load_optimization_study(destination)
    run_file.write_bytes(original)
    changed = deepcopy(json.loads(original))
    changed["stage_balances"][0]["cooling_required_w"] = 0.0
    run_file.write_text(json.dumps(changed))
    with pytest.raises(ValueError):
        load_optimization_study(destination)


def test_local_catalog_is_bundled_and_can_be_resolved_again(tmp_path: Path) -> None:
    fixture = ROOT / "examples" / "golden" / "gld_009"
    document = json.loads((fixture / "project.json").read_bytes())
    document["schema_version"] = 2
    document["scenarios"] = document["scenarios"][:1]
    document["scenarios"][0]["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "catalog-load",
        "kind": "nominal",
        "required_for_design": True,
        "required_stage_ids": ["stage-4k"],
    }
    project = SystemProjectV2.model_validate_json(json.dumps(document), strict=True)
    pin = InputProjectRef(
        project_id=project.project_id,
        project_fingerprint=input_fingerprint(normalize_authored_project(project)),
    )
    problem = OptimizationProblem(
        problem_id="catalog-study",
        mode="authored",
        authored_designs=(AuthoredDesignOption(option_id="catalog", project=pin),),
        required_cases=(required_cases(project)[0],),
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
    source_directory = tmp_path / "source"
    source_directory.mkdir()
    source_path = source_directory / "project.json"
    source_path.write_bytes(canonical_project_json(project))
    (source_directory / "catalog.json").write_bytes(
        (fixture / "catalog.json").read_bytes()
    )
    inputs = {pin.project_fingerprint: project}
    paths = {pin.project_fingerprint: source_path}
    registry = load_optimization_catalogs(problem, inputs, paths)
    study = run_optimization(
        problem, inputs, catalog_registry=registry, source_paths=paths
    )
    assert study.result.candidates[0].outcome == "feasible"
    destination = tmp_path / "study"
    save_optimization_study(destination, study)
    reopened = load_optimization_study(destination)
    assert reopened.source_paths is not None
    assert reopened.result == study.result
    replay_registry = load_optimization_catalogs(
        reopened.problem, reopened.input_projects, reopened.source_paths
    )
    replay = run_optimization(
        reopened.problem,
        reopened.input_projects,
        catalog_registry=replay_registry,
    )
    assert (
        replay.result.candidates[0].objectives == study.result.candidates[0].objectives
    )
    copied_catalog = (
        destination / "inputs" / pin.project_fingerprint[7:] / "catalog.json"
    )
    copied_catalog.write_bytes(b"{}")
    with pytest.raises(ValueError):
        load_optimization_study(destination)


def test_two_versions_of_one_catalog_can_be_archived(tmp_path: Path) -> None:
    source = cable_project(cable_document())
    construction = source.scenarios[0].system.cable_assemblies[0].construction
    source_path = tmp_path / "project.json"
    source_path.write_bytes(canonical_project_json(source))
    options = []
    for version in ("1.0.0", "2.0.0"):
        resource_path = f"cable-{version}.json"
        document: dict[str, Any] = {
            "manifest": {
                "catalog_id": "versioned-cables",
                "catalog_version": version,
                "content_hash": "sha256:" + "0" * 64,
                "source_kind": "user_snapshot",
                "resource_path": resource_path,
                "expected_evidence_status": "verified",
                "expected_licensing_status": "user_supplied",
            },
            "records": [
                {
                    "record_type": "cable",
                    "review_decision": "approved",
                    "record": construction.model_dump(mode="json"),
                }
            ],
        }
        document["manifest"]["content_hash"] = catalog_content_hash(document)
        (tmp_path / resource_path).write_text(json.dumps(document))
        pin = CatalogManifestReference.model_validate_json(
            json.dumps(document["manifest"]), strict=True
        )
        options.append(
            ConstructionOption(
                option_id=f"version-{version[0]}",
                construction=RecordReference(
                    catalog_id=pin.catalog_id,
                    record_id=construction.record_id,
                    record_version=construction.record_version,
                ),
                catalog_manifest=pin,
            )
        )
    problem = generated_problem(source, constructions=tuple(options))
    source_pin = cable_ref(source)
    inputs = {source_pin.project_fingerprint: source}
    paths = {source_pin.project_fingerprint: source_path}
    registry = load_optimization_catalogs(problem, inputs, paths)
    study = run_optimization(
        problem, inputs, catalog_registry=registry, source_paths=paths
    )
    destination = tmp_path / "versions-study"
    save_optimization_study(destination, study)
    reopened = load_optimization_study(destination)
    assert reopened.result == study.result
    assert all(item.outcome == "feasible" for item in reopened.result.candidates)
