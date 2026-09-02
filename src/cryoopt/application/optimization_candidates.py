"""Enumerate finite design choices without changing the declared workload."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import ValidationError

from cryoopt.application.optimization_workload import (
    OptimizationInputError,
    authored_case_issue,
    preflight_targets,
    validate_required_cases,
)
from cryoopt.contracts.diagnostics import (
    Diagnostic,
    Severity,
    pydantic_error_diagnostics,
)
from cryoopt.contracts.optimization_problem import (
    ConstructionOption,
    InputProjectRef,
    OptimizationProblem,
)
from cryoopt.contracts.optimization_result import CandidateOutcome
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.io.fingerprints import input_fingerprint
from cryoopt.normalization.project import normalize_authored_project

DecisionId = Literal["construction", "count", "design"]


@dataclass(frozen=True, slots=True)
class CandidateDraft:
    candidate_id: str
    assignment: tuple[tuple[DecisionId, str], ...]
    source_project_fingerprint: str
    project: SystemProjectV2 | None
    outcome: CandidateOutcome | None = None
    reason: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


def materialize_candidates(
    problem: OptimizationProblem,
    input_projects: Mapping[str, SystemProjectV2],
) -> tuple[CandidateDraft, ...]:
    """Build complete candidate projects in stable option-ID order."""
    if problem.mode == "generated_cable":
        assert problem.source_project is not None
        assert problem.generated_cable is not None
        source = _pinned_project(problem.source_project, input_projects)
        validate_required_cases(problem, source)
        preflight_targets(problem, source)
        _preflight_catalog_options(problem, source)
        return _generated_candidates(problem, source)
    options = sorted(problem.authored_designs, key=lambda item: item.option_id)
    projects = tuple(_pinned_project(item.project, input_projects) for item in options)
    for project in projects:
        preflight_targets(problem, project)
    baseline = projects[0]
    drafts: list[CandidateDraft] = []
    for index, (option, project) in enumerate(zip(options, projects, strict=True), 1):
        outcome, reason = authored_case_issue(problem, project, baseline)
        drafts.append(
            CandidateDraft(
                candidate_id=f"candidate-{index:04d}",
                assignment=(("design", option.option_id),),
                source_project_fingerprint=option.project.project_fingerprint,
                project=project if outcome is None else None,
                outcome=outcome,
                reason=reason,
                diagnostics=(
                    Diagnostic(
                        code="OPT_WORKLOAD_INCOMPARABLE",
                        severity=Severity.ERROR,
                        message=reason,
                    ),
                )
                if reason is not None
                else (),
            )
        )
    return tuple(drafts)


def _pinned_project(
    reference: InputProjectRef,
    projects: Mapping[str, SystemProjectV2],
) -> SystemProjectV2:
    project = projects.get(reference.project_fingerprint)
    if project is None:
        raise OptimizationInputError(
            f"input project {reference.project_fingerprint} is unavailable"
        )
    actual = input_fingerprint(normalize_authored_project(project))
    if (
        actual != reference.project_fingerprint
        or project.project_id != reference.project_id
    ):
        raise OptimizationInputError("input project does not match its pinned identity")
    return project


def _preflight_catalog_options(
    problem: OptimizationProblem, source: SystemProjectV2
) -> None:
    domain = problem.generated_cable
    assert domain is not None
    declared = {pin.catalog_id: pin for pin in source.catalog_manifests}
    for option in domain.construction_options:
        pin = option.catalog_manifest
        if pin is not None and (
            pin.catalog_id in declared and declared[pin.catalog_id] != pin
        ):
            raise OptimizationInputError(
                f"construction option {option.option_id} conflicts with "
                "a source catalog pin"
            )


def _generated_candidates(
    problem: OptimizationProblem, source: SystemProjectV2
) -> tuple[CandidateDraft, ...]:
    domain = problem.generated_cable
    source_ref = problem.source_project
    assert domain is not None
    assert source_ref is not None
    required = validate_required_cases(problem, source)
    for scenario in required:
        if (
            sum(
                item.cable_id == domain.assembly_id
                for item in scenario.system.cable_assemblies
            )
            != 1
        ):
            raise OptimizationInputError(
                f"assembly {domain.assembly_id} must occur in every required case"
            )
    required_scenario_ids = {item.scenario_id for item in required}
    drafts: list[CandidateDraft] = []
    constructions = sorted(domain.construction_options, key=lambda item: item.option_id)
    counts = sorted(domain.count_options, key=lambda item: item.option_id)
    for construction in constructions:
        for count in counts:
            candidate_id = f"candidate-{len(drafts) + 1:04d}"
            assignment: tuple[tuple[DecisionId, str], ...] = (
                ("construction", construction.option_id),
                ("count", count.option_id),
            )
            document = source.model_dump(mode="json")
            for scenario in document["scenarios"]:
                if scenario["scenario_id"] not in required_scenario_ids:
                    continue
                for cable in scenario["system"]["cable_assemblies"]:
                    if cable["cable_id"] == domain.assembly_id:
                        cable["construction"] = construction.construction.model_dump(
                            mode="json"
                        )
                        cable["count"] = count.count
            manifest_issue = _apply_catalog_pin(document, construction)
            if manifest_issue is not None:
                drafts.append(
                    CandidateDraft(
                        candidate_id,
                        assignment,
                        source_ref.project_fingerprint,
                        None,
                        "invalid",
                        manifest_issue,
                        (
                            Diagnostic(
                                code="OPT_CATALOG_PIN_CONFLICT",
                                severity=Severity.ERROR,
                                message=manifest_issue,
                            ),
                        ),
                    )
                )
                continue
            if not _has_catalog_reference(document):
                document["catalog_manifests"] = []
            try:
                project = SystemProjectV2.model_validate_json(
                    json.dumps(document), strict=True
                )
            except ValidationError as exc:
                drafts.append(
                    CandidateDraft(
                        candidate_id,
                        assignment,
                        source_ref.project_fingerprint,
                        None,
                        "invalid",
                        "; ".join(error["msg"] for error in exc.errors())[:1000],
                        pydantic_error_diagnostics(exc.errors()),
                    )
                )
                continue
            drafts.append(
                CandidateDraft(
                    candidate_id,
                    assignment,
                    source_ref.project_fingerprint,
                    project,
                )
            )
    return tuple(drafts)


def _apply_catalog_pin(
    document: dict[str, Any], option: ConstructionOption
) -> str | None:
    pin = option.catalog_manifest
    if pin is None:
        return None
    manifests = document["catalog_manifests"]
    expected = pin.model_dump(mode="json")
    for manifest in manifests:
        if manifest["catalog_id"] == pin.catalog_id:
            if manifest != expected:
                return f"catalog {pin.catalog_id} has a conflicting manifest pin"
            return None
    manifests.append(expected)
    return None


def _has_catalog_reference(value: object) -> bool:
    if isinstance(value, dict):
        if value.get("source_kind") == "catalog":
            return True
        return any(_has_catalog_reference(item) for item in value.values())
    if isinstance(value, list):
        return any(_has_catalog_reference(item) for item in value)
    return False


__all__ = [
    "CandidateDraft",
    "OptimizationInputError",
    "materialize_candidates",
]
